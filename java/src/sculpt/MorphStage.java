// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Process;
import android.util.Log;
import android.view.Choreographer;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;

/**
 * Where a Morph goes on by itself: a window over the host's, drawn by a thread of its own. The UI thread is free to
 * build the player meanwhile, and however long that holds it, the picture keeps moving.
 */
final class MorphStage extends SurfaceView implements SurfaceHolder.Callback, Choreographer.FrameCallback {
    /** One frame, on the stage's thread. False: nothing moves any more, the last picture stays. */
    interface Painter {
        boolean paint(Canvas canvas, long nanos);
    }

    private final Painter painter;
    private final WindowManager manager;
    private final Object lock = new Object();
    private HandlerThread thread;
    private Handler handler;
    private Choreographer frames;
    private boolean up, playing, asked;  // under lock
    private Runnable whenUp;

    private MorphStage(Context context, Painter painter) {
        super(context);
        this.painter = painter;
        manager = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
        setZOrderOnTop(true);
        getHolder().setFormat(PixelFormat.TRANSLUCENT);
        getHolder().addCallback(this);
    }

    /** Null: this window takes none over it, and the caller does without. */
    static MorphStage over(View host, Painter painter) {
        if (host.getWindowToken() == null) {
            return null;
        }
        try {
            MorphStage made = new MorphStage(host.getContext(), painter);
            WindowManager.LayoutParams place = new WindowManager.LayoutParams(host.getWidth(), host.getHeight(),
                    WindowManager.LayoutParams.TYPE_APPLICATION_PANEL,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                            | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                            | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
            place.token = host.getWindowToken();
            place.gravity = Gravity.TOP | Gravity.LEFT;
            int[] at = new int[2];
            host.getLocationInWindow(at);  // the player's own layout stands a little outside its window
            place.x = at[0];
            place.y = at[1];
            place.setTitle("SuccubusMorph");
            if (Build.VERSION.SDK_INT >= 30) {
                place.setFitInsetsTypes(0);
                place.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
            } else if (Build.VERSION.SDK_INT >= 28) {
                place.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            }
            made.manager.addView(made, place);
            made.thread = new HandlerThread("succubus-morph-stage", Process.THREAD_PRIORITY_DISPLAY);
            made.thread.start();
            made.handler = new Handler(made.thread.getLooper());
            return made;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph stage: " + e);
            return null;
        }
    }

    /** Runs then on the UI thread once there is something to draw on: at once, or when the window is there. */
    void ready(Runnable then) {
        boolean now;
        synchronized (lock) {
            now = up;
        }
        if (now) {
            then.run();
        } else {
            whenUp = then;
        }
    }

    void play() {
        synchronized (lock) {
            playing = true;
        }
        ask();
    }

    private void ask() {
        handler.post(new Runnable() {
            @Override
            public void run() {
                if (frames == null) {
                    frames = Choreographer.getInstance();
                }
                if (!asked) {
                    asked = true;
                    frames.postFrameCallback(MorphStage.this);
                }
            }
        });
    }

    @Override
    public void doFrame(long nanos) {
        asked = false;
        synchronized (lock) {
            if (!up || !playing) {
                return;
            }
            Canvas canvas = null;
            try {
                canvas = getHolder().getSurface().lockHardwareCanvas();
                canvas.drawColor(0, PorterDuff.Mode.CLEAR);
                playing = painter.paint(canvas, nanos);
            } catch (Throwable e) {
                Log.w("SculptPlayer", "morph stage: " + e);
                playing = false;
            } finally {
                if (canvas != null) {
                    getHolder().getSurface().unlockCanvasAndPost(canvas);
                }
            }
            if (playing) {
                asked = true;
                frames.postFrameCallback(this);
            }
        }
    }

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        synchronized (lock) {
            up = true;
        }
        Runnable then = whenUp;
        whenUp = null;
        if (then != null) {
            then.run();
        }
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        synchronized (lock) {  // a frame being drawn is let finish
            up = false;
        }
    }

    void close() {
        synchronized (lock) {
            playing = false;
            up = false;
        }
        whenUp = null;
        try {
            manager.removeViewImmediate(this);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph stage: " + e);
        }
        thread.quitSafely();
    }
}
