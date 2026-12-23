// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.Message;
import android.os.SystemClock;
import android.util.Log;
import android.view.FrameMetrics;
import android.view.Window;

import java.io.File;
import java.io.RandomAccessFile;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.Callable;

/**
 * The profiler's frame counts (Settings -> Graphics -> Load on the phone): Android's own FrameMetrics of the player's
 * window, summed on a thread of their own while the profiler is open. Python takes a window's sums once a second
 * (take) and the hitches (hitches) as lines of numbers: it cannot hold objects of this DEX. Nothing runs while it is off.
 *
 * A hitch is a frame the eye sees. What held it comes from two places: the frame's own phases, and a watcher thread
 * that asks the UI thread for an answer and, while there is none, looks at what it is doing.
 */
public final class Prof {
    private static final String TAG = "SculptPlayer";
    /** What a frame spends its time on, as hitches() names it: the same order as the phases in count(). */
    private static final String[] PHASES = {"wait", "touch", "anim", "layout", "draw", "gpu"};
    private static final int RING = 120; // frames the plate's chart shows
    private static final long ANSWER = 100_000_000L; // ns: a still picture may take this long to change
    private static final int HITCHES = 40; // kept until Python takes them
    private static final long PING = 60, STALL = 40, SAMPLE = 12; // ms: between questions, how long is silence, between looks

    private static HandlerThread thread;
    private static Thread watcher;
    private static Window window;
    private static Window.OnFrameMetricsAvailableListener listener;
    private static Callable<?> python; // names the Python line the UI thread is in, "" when it is in none

    // the window's sums, in nanoseconds; guarded by Prof.class
    private static int frames, janky;
    private static long total, worst, layout, draw, render, wait, deadline, ended;
    private static final ArrayDeque<String> hitches = new ArrayDeque<>();
    private static final ArrayDeque<Stall> stalls = new ArrayDeque<>();

    // the chart's frames, ms, as a ring; a late frame is below zero, a hitch by HITCH more
    static final float HITCH = 1e6f;
    static final float[] ring = new float[RING];
    static int at;
    private static long poked;
    private static int fresh;

    /** A silence of the UI thread, in uptime ms, and what it was busy with. */
    private static final class Stall {
        long from, to;
        String who;
    }

    private Prof() {
    }

    /** Starts counting the frames of w; true when this Android has FrameMetrics (7.0+). */
    public static synchronized boolean start(Window w) {
        stop();
        if (w == null || android.os.Build.VERSION.SDK_INT < 24) {
            return false;
        }
        try {
            thread = new HandlerThread("sculpt-prof");
            thread.start();
            listener = new Window.OnFrameMetricsAvailableListener() {
                @Override
                public void onFrameMetricsAvailable(Window win, FrameMetrics metrics, int dropped) {
                    count(metrics);
                }
            };
            w.addOnFrameMetricsAvailableListener(listener, new Handler(thread.getLooper()));
            window = w;
            reset();
            hitches.clear();
            stalls.clear();
            java.util.Arrays.fill(ring, 0f);
            watcher = new Thread("sculpt-prof-watch") {
                @Override
                public void run() {
                    watch(this);
                }
            };
            watcher.setDaemon(true);
            watcher.start();
            return true;
        } catch (Throwable e) {
            Log.w(TAG, "prof: " + e);
            stop();
            return false;
        }
    }

    public static synchronized void stop() {
        if (window != null && listener != null) {
            try {
                window.removeOnFrameMetricsAvailableListener(listener);
            } catch (Throwable ignored) {
            }
        }
        window = null;
        listener = null;
        python = null;
        if (watcher != null) {
            watcher.interrupt();
            watcher = null;
        }
        if (thread != null) {
            thread.quitSafely();
            thread = null;
        }
    }

    /** The frame budget, ns, for Androids that do not tell a frame's own deadline (before 12). */
    public static synchronized void budget(long nanos) {
        deadline = nanos;
    }

    /** Who can name the Python line of the UI thread; called on the watcher's thread while that thread is silent. */
    public static synchronized void python(Callable<?> namer) {
        python = namer;
    }

    private static void count(FrameMetrics m) {
        if (m.getMetric(FrameMetrics.FIRST_DRAW_FRAME) == 1) {
            return; // the window's first frame: its opening, not a hitch
        }
        long all = m.getMetric(FrameMetrics.TOTAL_DURATION);
        long[] parts = {
                m.getMetric(FrameMetrics.UNKNOWN_DELAY_DURATION),
                m.getMetric(FrameMetrics.INPUT_HANDLING_DURATION),
                m.getMetric(FrameMetrics.ANIMATION_DURATION),
                m.getMetric(FrameMetrics.LAYOUT_MEASURE_DURATION),
                m.getMetric(FrameMetrics.DRAW_DURATION),
                m.getMetric(FrameMetrics.SYNC_DURATION) + m.getMetric(FrameMetrics.COMMAND_ISSUE_DURATION)
                        + m.getMetric(FrameMetrics.SWAP_BUFFERS_DURATION),
        };
        synchronized (Prof.class) {
            long limit = deadline;
            if (android.os.Build.VERSION.SDK_INT >= 31) {
                long own = m.getMetric(FrameMetrics.DEADLINE);
                limit = own > 0 ? own : limit;
            }
            // As Android's own jank count: a frame waiting in the queue behind the one before it is not late while the
            // picture changes every frame. shownFor: how long the picture before it stayed, in a movement.
            long vsync = android.os.Build.VERSION.SDK_INT >= 26 ? m.getMetric(FrameMetrics.INTENDED_VSYNC_TIMESTAMP)
                    : System.nanoTime() - all;
            long end = vsync + all;
            long lost = end - Math.max(vsync + limit, ended + deadline);
            // a single frame on a still picture is not seen as a hitch, only as a slow answer to a tap
            boolean moving = vsync < ended + 3 * deadline;
            boolean late = limit > 0 && lost > deadline / 8 && (moving || all > ANSWER);
            long shownFor = Math.min(all, Math.max(0, end - ended));
            ended = end;
            // the frame's own work; a full queue holds SWAP_BUFFERS, so it is not counted
            long work = parts[0] + parts[1] + parts[2] + parts[3] + parts[4]
                    + m.getMetric(FrameMetrics.SYNC_DURATION) + m.getMetric(FrameMetrics.COMMAND_ISSUE_DURATION);
            long size = late ? Math.max(work, shownFor) : work;
            frames++;
            total += work;
            worst = Math.max(worst, size);
            janky += late ? 1 : 0;
            wait += parts[0] + parts[1] + parts[2];
            layout += parts[3];
            draw += parts[4];
            render += work - parts[0] - parts[1] - parts[2] - parts[3] - parts[4];
            boolean hitch = late && lost > Math.max(12_000_000L, deadline);
            ring[at] = hitch ? -size / 1e6f - HITCH : late ? -size / 1e6f : size / 1e6f;
            at = (at + 1) % RING;
            if (hitch) {
                int most = 0;
                for (int i = 1; i < parts.length; i++) {
                    most = parts[i] > parts[most] ? i : most;
                }
                long ms = size / 1_000_000L;
                long done = end / 1_000_000L; // a frame's times are on the same clock as uptimeMillis
                String who = most == 5 ? "" : holder(done - all / 1_000_000L, done);
                if (hitches.size() >= HITCHES) {
                    hitches.pollFirst();
                }
                hitches.add(System.currentTimeMillis() + "|" + ms + "|" + PHASES[most] + "|"
                        + parts[most] / 1_000_000L + "|" + who);
            }
            // while something moves, the chart follows it; a still player is left still
            fresh++;
            long now = SystemClock.uptimeMillis();
            if (now - poked > 120) {
                if (fresh >= 4) {
                    ProfView.poke();
                }
                fresh = 0;
                poked = now;
            }
        }
    }

    /** What the UI thread was busy with between these times (uptime ms), "" when it answered all along. */
    private static String holder(long from, long to) {
        String who = "";
        long longest = 0;
        for (Stall s : stalls) {
            long part = Math.min(to, s.to == 0 ? to : s.to) - Math.max(from, s.from);
            if (part > longest) {
                longest = part;
                who = s.who;
            }
        }
        return who;
    }

    // -- the watcher

    private static void watch(Thread me) {
        final Thread main = Looper.getMainLooper().getThread();
        final Object lock = new Object();
        final long[] answered = {0};
        Handler handler = new Handler(Looper.getMainLooper());
        long asked = 0;
        try {
            while (watcher == me) {
                asked++;
                final long id = asked;
                Message ping = Message.obtain(handler, new Runnable() {
                    @Override
                    public void run() {
                        synchronized (lock) {
                            answered[0] = id;
                            lock.notifyAll();
                        }
                    }
                });
                ping.setAsynchronous(true); // a frame waiting for its vsync does not hold it
                long sent = SystemClock.uptimeMillis();
                handler.sendMessage(ping);
                if (!answer(lock, answered, id, STALL)) {
                    silence(main, lock, answered, id, sent);
                }
                Thread.sleep(PING);
            }
        } catch (InterruptedException ignored) {
        } catch (Throwable e) {
            Log.w(TAG, "prof: watcher: " + e);
        }
    }

    private static boolean answer(Object lock, long[] answered, long id, long ms) throws InterruptedException {
        long until = SystemClock.uptimeMillis() + ms;
        synchronized (lock) {
            while (answered[0] < id) {
                long left = until - SystemClock.uptimeMillis();
                if (left <= 0) {
                    return false;
                }
                lock.wait(left);
            }
        }
        return true;
    }

    /** The UI thread does not answer: looks at it until it does, and keeps the name seen most often. */
    private static void silence(Thread main, Object lock, long[] answered, long id, long sent)
            throws InterruptedException {
        Stall stall = new Stall();
        stall.from = sent;
        stall.who = "";
        synchronized (Prof.class) {
            stalls.add(stall);
            while (stalls.size() > 12) {
                stalls.pollFirst();
            }
        }
        Map<String, Integer> seen = new HashMap<>();
        int most = 0;
        for (int i = 0; i < 200; i++) {
            String name = name(main.getStackTrace());
            if (!name.isEmpty()) {
                Integer before = seen.get(name);
                int times = before == null ? 1 : before + 1;
                seen.put(name, times);
                if (times > most) {
                    most = times;
                    synchronized (Prof.class) {
                        stall.who = name;
                    }
                }
            }
            if (answer(lock, answered, id, SAMPLE)) {
                break;
            }
        }
        synchronized (Prof.class) {
            stall.to = SystemClock.uptimeMillis();
        }
    }

    /** The innermost line that is not Android's own: a Python one by its file, a Java one by class and method. */
    private static String name(StackTraceElement[] stack) {
        for (StackTraceElement line : stack) {
            String type = line.getClassName();
            if (type.startsWith("com.chaquo.")) {
                Callable<?> namer;
                synchronized (Prof.class) {
                    namer = python;
                }
                try {
                    Object said = namer == null ? null : namer.call();
                    String text = said == null ? "" : said.toString();
                    return text.isEmpty() ? "Python" : text;
                } catch (Throwable e) {
                    return "Python";
                }
            }
            if (type.startsWith("android.") || type.startsWith("androidx.") || type.startsWith("java.")
                    || type.startsWith("javax.") || type.startsWith("jdk.") || type.startsWith("sun.")
                    || type.startsWith("libcore.") || type.startsWith("dalvik.") || type.startsWith("com.android.")
                    || type.startsWith("kotlin") || type.startsWith("de.robv.") || type.startsWith("org.lsposed.")
                    || type.startsWith("top.canyie.") || type.startsWith("LSPHooker") || type.startsWith("sculpt.Prof")) {
                continue;
            }
            int package_ = type.lastIndexOf('.');
            return type.substring(package_ + 1) + "." + line.getMethodName();
        }
        return "";
    }

    // -- for Python

    private static void reset() {
        frames = janky = 0;
        total = worst = layout = draw = render = wait = 0;
    }

    /** The sums since the last take, and a new window: "frames janky total worst layout draw render wait" (ns). */
    public static synchronized String take() {
        String line = frames + " " + janky + " " + total + " " + worst + " " + layout + " " + draw + " " + render + " " + wait;
        reset();
        return line;
    }

    /** The hitches since the last call, one a line: "time|ms|phase|the phase's ms|who", oldest first. */
    private static HashMap<String, Long> spent = new HashMap<>();

    /** The processor time of each thread since the last call, "id|ticks|name" a line, idle ones left out. Read here and
     * not in Python: 150 files, and Python would be busy with them for as long. Off the UI thread. */
    public static String threads() {
        HashMap<String, Long> now = new HashMap<>();
        StringBuilder out = new StringBuilder();
        String[] ids = new File("/proc/self/task").list();
        byte[] bytes = new byte[512];
        for (String id : ids == null ? new String[0] : ids) {
            try (RandomAccessFile file = new RandomAccessFile("/proc/self/task/" + id + "/stat", "r")) {
                String line = new String(bytes, 0, Math.max(0, file.read(bytes)));
                int from = line.indexOf('('), to = line.lastIndexOf(')');
                String[] fields = line.substring(to + 2).split(" ", 14);
                long ticks = Long.parseLong(fields[11]) + Long.parseLong(fields[12]);
                now.put(id, ticks);
                Long before = spent.get(id);
                if (before != null && ticks > before) {
                    out.append(id).append('|').append(ticks - before).append('|').append(line, from + 1, to).append('\n');
                }
            } catch (Exception gone) {  // a thread that has just ended
            }
        }
        spent = now;
        return out.toString();
    }

    public static synchronized String hitches() {
        StringBuilder out = new StringBuilder();
        for (String hitch : hitches) {
            out.append(out.length() == 0 ? "" : "\n").append(hitch);
        }
        hitches.clear();
        return out.toString();
    }

    /** The frame the chart draws its line at, ms. */
    static synchronized float budgetMs() {
        return deadline > 0 ? deadline / 1e6f : 16.7f;
    }
}
