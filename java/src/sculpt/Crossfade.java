// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
// The way of taking the playing deck from MediaController follows Mornye Player
// (based on Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).
package sculpt;

import android.animation.ValueAnimator;
import android.os.SystemClock;
import android.view.Choreographer;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;

/**
 * Crossfade between two songs: two of the client's players sound at once for a while.
 *
 * MediaController keeps one player (audioPlayer) and releases it in playMessage(). detach() takes the playing one
 * out of that field just before the next song starts, so the client leaves it alone; attach() then fades it out
 * while the client's new player fades in. Every volume step runs here on the frame clock: Python only decides
 * when a song changes. The client's own delegate of the old player stops reacting once a new one exists (its tag
 * no longer matches playerNum), so the old song ending inside a fade does not skip a song.
 */
public final class Crossfade {
    private Crossfade() {
    }

    private static final float VOLUME_DUCK = 0.2f; // MediaController.VOLUME_DUCK
    private static final int AUDIO_NO_FOCUS_CAN_DUCK = 1;

    private static final class Fade {
        Object out; // the old player, released at the end
        float outFrom;
        Object in; // the client's new player; null until it exists
        boolean inDone;
        long start;
        long ms;
    }

    private static final ArrayList<Fade> fades = new ArrayList<>();
    private static Object pending;
    private static float pendingFrom;
    private static Object controller;
    private static boolean ticking;

    private static Field audioPlayer;
    private static Field[] optional; // reporter, audioVolumeAnimator, playingMessageObject, isPaused, audioVolume, audioFocus, isSilent
    private static Method setPlayerVolume;

    private static final Choreographer.FrameCallback TICK = new Choreographer.FrameCallback() {
        @Override
        public void doFrame(long frameTimeNanos) {
            ticking = false;
            step();
        }
    };

    private static Field field(Class<?> cls, String name) {
        try {
            Field f = cls.getDeclaredField(name);
            f.setAccessible(true);
            return f;
        } catch (Throwable e) {
            return null;
        }
    }

    private static void bind(Object mc) throws Exception {
        if (audioPlayer != null && controller == mc) {
            return;
        }
        Class<?> cls = mc.getClass();
        audioPlayer = cls.getDeclaredField("audioPlayer");
        audioPlayer.setAccessible(true);
        String[] names = {"reporter", "audioVolumeAnimator", "playingMessageObject", "isPaused", "audioVolume", "audioFocus", "isSilent"};
        optional = new Field[names.length];
        for (int i = 0; i < names.length; i++) {
            optional[i] = field(cls, names[i]);
        }
        try {
            setPlayerVolume = cls.getDeclaredMethod("setPlayerVolume");
            setPlayerVolume.setAccessible(true);
        } catch (Throwable e) {
            setPlayerVolume = null;
        }
        controller = mc;
    }

    private static Object get(int index) {
        try {
            Field f = optional[index];
            return f != null ? f.get(controller) : null;
        } catch (Throwable e) {
            return null;
        }
    }

    /** The volume MediaController gives its player now (setPlayerVolume without the cast). */
    private static float target() {
        Object silent = get(6);
        if (silent instanceof Boolean && (Boolean) silent) {
            return 0f;
        }
        Object focus = get(5);
        float volume = focus instanceof Integer && (Integer) focus == AUDIO_NO_FOCUS_CAN_DUCK ? VOLUME_DUCK : 1f;
        Object level = get(4);
        return level instanceof Float ? volume * (Float) level : volume;
    }

    private static boolean paused() {
        Object value = get(3);
        return value instanceof Boolean && (Boolean) value;
    }

    private static void call(Object target, String name, Class<?>[] types, Object... args) {
        if (target == null) {
            return;
        }
        try {
            Method m = target.getClass().getMethod(name, types);
            m.invoke(target, args);
        } catch (Throwable ignored) {
        }
    }

    private static Method setVolume; // VideoPlayer.setVolume(float), looked up once: it runs on every frame of a fade

    private static void volume(Object player, float value) {
        if (player == null) {
            return;
        }
        try {
            if (setVolume == null || setVolume.getDeclaringClass() != player.getClass()) {
                setVolume = player.getClass().getMethod("setVolume", float.class);
            }
            setVolume.invoke(player, Math.max(0f, Math.min(1f, value)));
        } catch (Throwable ignored) {
        }
    }

    /**
     * Takes the playing player out of MediaController (what cleanupPlayer() would do for it, without releasing
     * it). Returns "ok", or why not: then nothing changed and the client switches songs its own way.
     */
    public static String detach(Object mc) {
        try {
            bind(mc);
            Object player = audioPlayer.get(mc);
            if (player == null) {
                return "no player";
            }
            if (pending != null) {
                release(pending); // a detach without attach: it is not left playing
            }
            Object reporter = get(0);
            if (reporter != null) {
                call(reporter, "destroy", new Class<?>[0]);
                try {
                    optional[0].set(mc, null);
                } catch (Throwable ignored) {
                }
            }
            Object animator = get(1);
            if (animator instanceof ValueAnimator) {
                ((ValueAnimator) animator).removeAllUpdateListeners();
                ((ValueAnimator) animator).cancel();
            }
            call(player, "stopPausingOthers", new Class<?>[0]);
            try {
                player.getClass().getField("allowMultipleInstances").setBoolean(player, true);
            } catch (Throwable ignored) {
            }
            Object message = get(2);
            if (message != null) {
                try {
                    Class<?> theme = Class.forName("org.telegram.ui.ActionBar.Theme", false, mc.getClass().getClassLoader());
                    for (Method m : theme.getMethods()) {
                        if (m.getName().equals("unrefAudioVisualizeDrawable") && m.getParameterTypes().length == 1) {
                            m.invoke(null, message);
                            break;
                        }
                    }
                } catch (Throwable ignored) {
                }
            }
            pendingFrom = target();
            audioPlayer.set(mc, null);
            pending = player;
            return "ok";
        } catch (Throwable e) {
            return "failed: " + e;
        }
    }

    /** After the client started the next song: the detached player fades out and the new one in, over ms. */
    public static String attach(Object mc, int ms) {
        Object out = pending;
        pending = null;
        if (out == null) {
            return "nothing detached";
        }
        try {
            bind(mc);
            Fade fade = new Fade();
            fade.out = out;
            fade.outFrom = pendingFrom;
            fade.ms = Math.max(50, ms);
            fade.start = SystemClock.uptimeMillis();
            Object now = audioPlayer.get(mc);
            if (now != null && now != out) {
                fade.in = now;
                volume(now, 0f);
            }
            fades.add(fade);
            schedule();
            return fade.in != null ? "ok" : "ok, no new player yet";
        } catch (Throwable e) {
            release(out);
            return "failed: " + e;
        }
    }

    /** Fades running now. */
    public static int running() {
        return fades.size();
    }

    /** Every fade ends at once: old players released, the new one at its normal volume (plugin unload). */
    public static void stopAll() {
        if (pending != null) {
            release(pending);
            pending = null;
        }
        for (Fade fade : fades) {
            release(fade.out);
        }
        fades.clear();
        restoreVolume();
    }

    private static void release(Object player) {
        call(player, "releasePlayer", new Class<?>[]{boolean.class}, true);
    }

    private static void restoreVolume() {
        try {
            if (setPlayerVolume != null && controller != null) {
                setPlayerVolume.invoke(controller);
            }
        } catch (Throwable ignored) {
        }
    }

    private static void schedule() {
        if (!ticking && !fades.isEmpty()) {
            ticking = true;
            Choreographer.getInstance().postFrameCallback(TICK);
        }
    }

    private static void step() {
        if (fades.isEmpty()) {
            return;
        }
        long now = SystemClock.uptimeMillis();
        boolean paused = paused();
        Object current = null;
        try {
            current = audioPlayer.get(controller);
        } catch (Throwable ignored) {
        }
        float level = target();
        boolean restore = false;
        for (int i = fades.size() - 1; i >= 0; i--) {
            Fade fade = fades.get(i);
            float t = Math.min(1f, (now - fade.start) / (float) fade.ms);
            if (fade.in == null && current != null && current != fade.out && !fade.inDone) {
                fade.in = current; // the new song started late (it was still loading)
            }
            boolean finished = t >= 1f || paused;
            if (fade.out != null) {
                if (finished) {
                    release(fade.out);
                    fade.out = null;
                } else {
                    volume(fade.out, fade.outFrom * (float) Math.cos(t * Math.PI / 2));
                }
            }
            if (fade.in != null && !fade.inDone) {
                if (fade.in != current) {
                    fade.inDone = true; // another song was chosen meanwhile: the client owns that one
                } else if (finished) {
                    fade.inDone = true;
                    restore = true;
                } else {
                    volume(fade.in, level * (float) Math.sin(t * Math.PI / 2));
                }
            }
            if (fade.out == null && (fade.inDone || fade.in == null && finished)) {
                fades.remove(i);
            }
        }
        if (restore) {
            restoreVolume();
        }
        schedule();
    }
}
