// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
// The way of taking the playing deck from MediaController follows Mornye Player
// (based on Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).
package sculpt;

import android.animation.ValueAnimator;
import android.media.audiofx.AudioEffect;
import android.media.audiofx.Equalizer;
import android.media.audiofx.PresetReverb;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayList;

/**
 * Crossfade between two songs: two of the client's players sound at once for a while.
 *
 * MediaController keeps one player (audioPlayer) and releases it in playMessage(). detach() takes the playing one
 * out of that field just before the next song starts, so the client leaves it alone; attach() then fades it out
 * while the client's new player fades in. Every volume step runs here on a main-thread timer (not the frame clock:
 * it stops while Telegram is in the background or the screen is off, and the music goes on then): Python only decides
 * when a song changes. The client's own delegate of the old player stops reacting once a new one exists (its tag
 * no longer matches playerNum), so the old song ending inside a fade does not skip a song.
 *
 * A planned crossfade switches the song on the screen in its middle (P-84): lead() starts the next song on a player
 * of its own while the client's player still has the old one; early in the fade (transitions.SWITCH_AT) Python calls playNextMessage(), the old player
 * is detached as usual and handOver() puts the lead player in place of the client's new one, its listeners moved
 * over. The new song goes on without a break, and the title and the cover change in the middle of the fade.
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
        // AutoMix: the plan's beat matching (planStart < 0 for a plain crossfade)
        long planStart = -1; // ms in the old song where the fade starts
        long inStart; // ms in the new song where it starts
        float rate = 1f; // the new song's speed at first, back to 1 over RECOVERY after the fade
        int effect; // EFFECT_*
        boolean assisted; // the old song's bass goes away (no shared beat, but both have a pulse)
        boolean seeked, aligned, volumeDone;
        long alignedAt;
        float userSpeed = 1f, pitch = 1f, rateNow = 1f, wetNow;
        Sound sound; // EFFECT_* or the bass cut on the old song
        // AutoMix on the song passport (P-84)
        int curve; // CURVE_*
        float outGain = 1f; // the old song goes down to this while it fades (it was louder)
        float inGain = 1f; // the new song starts this much quieter (it is louder), back to 1 over RECOVERY
        float inGainNow = 1f;
        boolean swap; // bass swap: the old song's bass goes and the new one's comes in the middle of the fade
        Sound inSound;
        boolean inTried;
        float inWetNow = -1f;
        // the switch in the middle (P-84)
        boolean leading; // in is the lead player, out is still the client's
        boolean outMulti; // the old player's allowMultipleInstances before the lead started
        float outNow = 1f; // the old player's volume last set
    }

    /**
     * A system effect on a player's audio session. Every step of its life is several calls into the audio server, a new one
     * takes 45 ms: they run on a thread of their own, in order. On the UI thread they stopped the visualizer a few seconds
     * before the end of every song (P-221).
     */
    private static final class Sound {
        static final int BASS = 0, HIGHS = 1, ECHO = 2; // what is taken away, or the reverb
        private static Handler thread;
        private final int kind;
        private AudioEffect effect;

        Sound(final int kind, final int session) {
            this.kind = kind;
            post(() -> effect = kind == ECHO ? new PresetReverb(0, session) : new Equalizer(0, session));
            if (kind == ECHO) {
                post(() -> ((PresetReverb) effect).setPreset(PresetReverb.PRESET_LARGEHALL));
            }
        }

        private static void post(final Runnable work) {
            if (thread == null) {
                HandlerThread made = new HandlerThread("succubus-fade-fx");
                made.start();
                thread = new Handler(made.getLooper());
            }
            thread.post(() -> {
                try {
                    work.run();
                } catch (Throwable ignored) { // no such effect on this phone, or its session is gone
                }
            });
        }

        /** How much of it is heard, 0..1. */
        void wet(final float wet) {
            post(() -> {
                if (effect instanceof Equalizer) {
                    Equalizer eq = (Equalizer) effect;
                    short low = eq.getBandLevelRange()[0];
                    short bands = eq.getNumberOfBands();
                    for (short b = 0; b < bands; b++) {
                        int hz = eq.getCenterFreq(b) / 1000;
                        boolean cut = kind == HIGHS ? hz > 1200 : hz < 260;
                        eq.setBandLevel(b, (short) (cut ? low * wet : 0));
                    }
                }
                if (effect != null) {
                    effect.setEnabled(wet > (kind == ECHO ? 0.05f : 0.01f));
                }
            });
        }

        void release() {
            post(() -> {
                if (effect != null) {
                    effect.release();
                    effect = null;
                }
            });
        }

        /** Nothing fades any more, the plugin goes: what was posted still runs. */
        static void end() {
            if (thread != null) {
                thread.getLooper().quitSafely();
                thread = null;
            }
        }
    }

    /** The fade's shape: equal power all the way, equal power on an S (both hold longer), a quick switch mid-way. */
    public static final int CURVE_SMOOTH = 0, CURVE_S = 1, CURVE_CUT = 2;

    public static final int EFFECT_NONE = 0, EFFECT_MUFFLED = 1, EFFECT_ECHO = 2;
    private static final long RECOVERY = 8000;

    private static final ArrayList<Fade> fades = new ArrayList<>();
    private static Object pending;
    private static long pendingAt; // when detach() ran: a playMessage() that never ends in attach() does not hold the volume for good
    private static float pendingFrom;
    private static Object controller;
    private static boolean ticking;

    private static Field audioPlayer;
    private static Field[] optional; // reporter, audioVolumeAnimator, playingMessageObject, isPaused, audioVolume, audioFocus, isSilent
    private static Method setPlayerVolume;

    private static final long STEP_MS = 16;
    private static Handler handler;
    private static final Runnable TICK = new Runnable() {
        @Override
        public void run() {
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
            pendingAt = SystemClock.uptimeMillis();
            return "ok";
        } catch (Throwable e) {
            return "failed: " + e;
        }
    }

    /** After the client started the next song: the detached player fades out and the new one in, over ms. */
    public static String attach(Object mc, int ms) {
        return attachMix(mc, ms, -1, 0, 1f, EFFECT_NONE, false);
    }

    /**
     * attach() with an AutoMix plan: the new song starts at inStartMs, at rate times its speed (back to normal over
     * RECOVERY after the fade), its beat lined up with the old one's (planStartMs is where the fade was planned in the
     * old song; -1: no beat matching). effect shapes the old song while it goes.
     */
    public static String attachMix(Object mc, int ms, int planStartMs, int inStartMs, float rate, int effect, boolean assisted) {
        return attachPlan(mc, ms, planStartMs, inStartMs, rate, effect, assisted, CURVE_SMOOTH, 1f, 1f, false);
    }

    /**
     * attachMix() with the passport's plan: curve is CURVE_*, outGain and inGain level the two songs' loudness (each at
     * most 1), swap trades the songs' bass in the middle of the fade.
     */
    public static String attachPlan(Object mc, int ms, int planStartMs, int inStartMs, float rate, int effect,
                                    boolean assisted, int curve, float outGain, float inGain, boolean swap) {
        Fade lead = leadFade();
        if (lead != null) {
            dropLead(lead, false); // another song was chosen while the next one led
            if (lead.out == pending) {
                pendingFrom = Math.min(pendingFrom, lead.outNow);
            }
        }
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
            configure(fade, ms, planStartMs, inStartMs, rate, effect, assisted, curve, outGain, inGain, swap);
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

    private static void configure(Fade fade, int ms, int planStartMs, int inStartMs, float rate, int effect,
                                  boolean assisted, int curve, float outGain, float inGain, boolean swap) {
        fade.ms = Math.max(50, ms);
        fade.start = SystemClock.uptimeMillis();
        fade.planStart = planStartMs;
        fade.inStart = Math.max(0, inStartMs);
        fade.rate = rate > 0.5f && rate < 2f ? rate : 1f;
        fade.effect = effect;
        fade.assisted = assisted;
        fade.curve = curve;
        fade.outGain = Math.max(0.25f, Math.min(1f, outGain));
        fade.inGain = fade.inGainNow = Math.max(0.25f, Math.min(1f, inGain));
        fade.swap = swap && effect == EFFECT_NONE;
        if (fade.swap) {
            fade.assisted = true; // the old song's bass cut, on the swap's timing
        }
        if (effect != EFFECT_NONE || fade.assisted) {
            outEffects(fade);
        }
    }

    // -- the switch in the middle (P-84)

    private static Fade leadFade() {
        for (Fade fade : fades) {
            if (fade.leading) {
                return fade;
            }
        }
        return null;
    }

    private static Method oneArg(Class<?> cls, String name) {
        for (Method m : cls.getMethods()) {
            if (m.getName().equals(name) && m.getParameterTypes().length == 1) {
                return m;
            }
        }
        return null;
    }

    /** A delegate that does nothing: VideoPlayer calls its delegate without a null check. */
    private static Object quiet(ClassLoader loader, Class<?> type) {
        return Proxy.newProxyInstance(loader, new Class<?>[]{type}, (proxy, m, args) -> {
            Class<?> r = m.getReturnType();
            if (m.getName().equals("equals")) {
                return args != null && args.length == 1 && proxy == args[0];
            }
            if (m.getName().equals("hashCode")) {
                return System.identityHashCode(proxy);
            }
            if (m.getName().equals("toString")) {
                return "sculpt.Crossfade.quiet";
            }
            if (r == boolean.class) {
                return false;
            }
            if (r == int.class) {
                return 0;
            }
            if (r == long.class) {
                return 0L;
            }
            if (r == float.class) {
                return 0f;
            }
            return null;
        });
    }

    /** The value of the field of cls (or its parents) holding the type setter takes: names may be shrunk away. */
    private static Field fieldOfType(Class<?> cls, Class<?> type) {
        for (Class<?> c = cls; c != null && c != Object.class; c = c.getSuperclass()) {
            for (Field f : c.getDeclaredFields()) {
                if (f.getType() == type && !java.lang.reflect.Modifier.isStatic(f.getModifiers())) {
                    f.setAccessible(true);
                    return f;
                }
            }
        }
        return null;
    }

    /**
     * The next song starts on a player of its own, silent, while the client's player keeps the old one: the fade
     * (ms, the plan as in attachPlan) runs between the two. Python switches songs early in the fade and calls handOver().
     * Returns "ok", or why not: then nothing changed.
     */
    public static String lead(Object mc, String path, int ms, int planStartMs, int inStartMs, float rate, int effect,
                              boolean assisted, int curve, float outGain, float inGain, boolean swap) {
        Object player = null;
        try {
            bind(mc);
            Fade old = leadFade();
            if (old != null) {
                dropLead(old, true);
            }
            Object out = audioPlayer.get(mc);
            if (out == null || pending != null) {
                return out == null ? "no player" : "a switch is on";
            }
            ClassLoader loader = mc.getClass().getClassLoader();
            Class<?> type = Class.forName("org.telegram.ui.Components.VideoPlayer", true, loader);
            try {
                // pauseOther false: a player made with new VideoPlayer() tells the client it started, and the client
                // pauses its own song, the one this fade is leaving
                player = type.getConstructor(boolean.class, boolean.class).newInstance(false, false);
            } catch (NoSuchMethodException e) {
                player = type.getConstructor().newInstance();
            }
            Method setDelegate = oneArg(type, "setDelegate");
            if (setDelegate == null) {
                throw new NoSuchMethodException("VideoPlayer.setDelegate");
            }
            setDelegate.invoke(player, quiet(loader, setDelegate.getParameterTypes()[0]));
            Method setVisualizer = oneArg(type, "setAudioVisualizerDelegate");
            if (setVisualizer != null) {
                // the client puts its beat analyzer (RhythmTap) only into a player that has a visualizer when it is
                // built: without one the song after a switch in the middle had no beat until the next song
                setVisualizer.invoke(player, quiet(loader, setVisualizer.getParameterTypes()[0]));
            }
            Field multi = type.getField("allowMultipleInstances");
            multi.setBoolean(player, true);
            Fade fade = new Fade();
            fade.leading = true;
            fade.out = out;
            fade.in = player;
            fade.outFrom = fade.outNow = target();
            try {
                fade.outMulti = multi.getBoolean(out);
                multi.setBoolean(out, true); // the lead starting must not pause it
            } catch (Throwable ignored) {
            }
            try {
                Object params = exo(out).getClass().getMethod("getPlaybackParameters").invoke(exo(out));
                fade.userSpeed = params.getClass().getField("speed").getFloat(params);
                fade.pitch = params.getClass().getField("pitch").getFloat(params);
            } catch (Throwable ignored) {
            }
            configure(fade, ms, planStartMs, inStartMs, rate, effect, assisted, curve, outGain, inGain, swap);
            type.getMethod("preparePlayer", android.net.Uri.class, String.class)
                    .invoke(player, android.net.Uri.fromFile(new java.io.File(path)), "other");
            call(player, "setStreamType", new Class<?>[]{int.class}, android.media.AudioManager.STREAM_MUSIC);
            volume(player, 0f);
            type.getMethod("play").invoke(player);
            fades.add(fade);
            schedule();
            return "ok";
        } catch (Throwable e) {
            release(player);
            return "failed: " + e;
        }
    }

    /** True while a lead player has the next song and the switch has not happened. */
    public static boolean leading() {
        return leadFade() != null;
    }

    /** Where the lead player is in the next song (ms), or -1. */
    public static long leadPosition() {
        Fade fade = leadFade();
        return fade != null ? position(fade.in) : -1;
    }

    /** The switch will not happen (a seek, a pause): the lead player goes, the old song gets its own volume back. */
    public static void dropLead() {
        Fade fade = leadFade();
        if (fade != null) {
            dropLead(fade, true);
        }
    }

    private static void dropLead(Fade fade, boolean restore) {
        fade.leading = false;
        releaseIn(fade);
        retire(fade.in);
        fade.in = null;
        fade.inDone = true;
        releaseSound(fade);
        try {
            fade.out.getClass().getField("allowMultipleInstances").setBoolean(fade.out, fade.outMulti);
        } catch (Throwable ignored) {
        }
        fade.out = null; // the client's player: not released here
        fades.remove(fade);
        if (restore) {
            restoreVolume();
        }
        log("crossfade: the switch in the middle dropped");
    }

    /**
     * After the playMessage() of the switch: the client's new player gives way to the lead one, which already plays
     * the song. Without a lead (or it failed) the detached player fades out over fallbackMs the usual way.
     */
    public static String handOver(Object mc, int fallbackMs) {
        Fade fade = leadFade();
        Object out = pending;
        try {
            bind(mc);
            Object fresh = audioPlayer.get(mc);
            if (fade == null || out == null || fade.out != out || fresh == null || fresh == out || fresh == fade.in) {
                return "fallback, " + attach(mc, fallbackMs);
            }
            Object lead = fade.in;
            Class<?> type = fresh.getClass();
            Method setDelegate = oneArg(type, "setDelegate");
            Method setVisualizer = oneArg(type, "setAudioVisualizerDelegate");
            Field delegate = setDelegate != null ? fieldOfType(type, setDelegate.getParameterTypes()[0]) : null;
            if (delegate == null) {
                return "fallback (no delegate), " + attach(mc, fallbackMs);
            }
            Object listener = delegate.get(fresh);
            setDelegate.invoke(lead, listener);
            setDelegate.invoke(fresh, quiet(type.getClassLoader(), setDelegate.getParameterTypes()[0]));
            if (setVisualizer != null) {
                Field visualizer = fieldOfType(type, setVisualizer.getParameterTypes()[0]);
                if (visualizer != null) {
                    setVisualizer.invoke(lead, visualizer.get(fresh));
                    setVisualizer.invoke(fresh, (Object) null);
                }
            }
            Object reporter = get(0);
            if (reporter != null && exo(lead) != null) {
                try {
                    Method get = oneArg(reporter.getClass(), "getPlayerListener");
                    Method add = oneArg(exo(lead).getClass(), "addListener");
                    if (get != null && add != null) {
                        add.invoke(exo(lead), get.invoke(reporter, exo(lead)));
                    }
                } catch (Throwable ignored) {
                }
            }
            try {
                Field multi = type.getField("allowMultipleInstances");
                multi.setBoolean(lead, multi.getBoolean(fresh));
            } catch (Throwable ignored) {
            }
            pending = null;
            audioPlayer.set(mc, lead);
            retire(fresh);
            fade.leading = false;
            fade.outFrom = pendingFrom;
            log("crossfade: switched in the middle, %d ms in, the new song at %d ms",
                    SystemClock.uptimeMillis() - fade.start, position(lead));
            return "ok";
        } catch (Throwable e) {
            if (pending != null && fade != null) {
                return "fallback (" + e + "), " + attach(mc, fallbackMs);
            }
            return "failed: " + e;
        }
    }

    /** Fades running now. */
    public static int running() {
        return fades.size();
    }

    private static boolean detached() {
        return pending != null && SystemClock.uptimeMillis() - pendingAt < 3000;
    }

    /**
     * True while the incoming player's volume belongs to the fade: from detach() until its fade-in ends. The client's
     * own setPlayerVolume() (playMessage, its 300 ms volume animator, audio focus) gives that player full volume, so
     * the hook skips those calls; the steps below set the volume.
     */
    public static boolean holds() {
        try {
            if (controller == null) {
                return false;
            }
            if (detached()) {
                return true;
            }
            Object current = audioPlayer.get(controller);
            for (Fade fade : fades) {
                if (!fade.inDone && !fade.volumeDone && (fade.in == null || fade.in == current)) {
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    /**
     * Before the client starts the player (VideoPlayer.play): a song that is about to fade in begins at silence. A
     * new player has full volume until someone lowers it, and attach() only runs after playMessage() has returned.
     */
    public static void silence(Object player) {
        try {
            if (player == null || controller == null || audioPlayer.get(controller) != player) {
                return;
            }
            boolean waiting = detached();
            for (Fade fade : fades) {
                waiting |= fade.in == null && !fade.inDone; // its song is still loading: the player is new
            }
            if (waiting) {
                volume(player, 0f);
            }
        } catch (Throwable ignored) {
        }
    }

    /** Updates the target speed and pitch on active fades when the listener changes them mid-transition. */
    public static void updateSpeed(float userSpeed, float pitch) {
        if (fades.isEmpty()) {
            return;
        }
        Object current = null;
        if (audioPlayer != null && controller != null) {
            try {
                current = audioPlayer.get(controller);
            } catch (Throwable ignored) {
            }
        }
        for (Fade fade : fades) {
            if (!fade.inDone && (fade.in == null || fade.in == current || fade.leading)) {
                fade.userSpeed = userSpeed;
                fade.pitch = pitch;
                if (fade.in != null && fade.seeked && (fade.rateNow != 1f || fade.leading)) {
                    speed(fade, fade.rateNow); // the lead player is not the client's: it never gets the new speed itself
                }
            }
        }
    }

    /** Every fade ends at once: old players released, the new one at its normal volume (plugin unload). */
    public static void stopAll() {
        if (pending != null) {
            release(pending);
            pending = null;
        }
        for (Fade fade : new ArrayList<>(fades)) {
            if (fade.leading) {
                dropLead(fade, true);
                continue;
            }
            releaseSound(fade);
            release(fade.out);
            fade.out = null;
            releaseIn(fade);
            if (fade.in != null && !fade.inDone && fade.rateNow != 1f) {
                speed(fade, 1f);
            }
        }
        fades.clear();
        Sound.end();
        restoreVolume();
    }

    private static void release(Object player) {
        call(player, "releasePlayer", new Class<?>[]{boolean.class}, true);
    }

    /**
     * Silent at once, let go a moment later (the client's own way with its videos). A release waits for the player's thread:
     * 30 to 60 ms on the UI thread while it still plays, next to nothing once it has stopped.
     */
    private static void retire(Object player) {
        if (player == null) {
            return;
        }
        volume(player, 0f);
        try {
            player.getClass().getMethod("releasePlayerDeferred", long.class).invoke(player, RETIRE_MS);
        } catch (Throwable e) {
            release(player);
        }
    }

    private static final long RETIRE_MS = 400;

    private static void releaseIn(Fade fade) {
        if (fade.inSound != null) {
            fade.inSound.release();
            fade.inSound = null;
        }
    }

    private static void releaseSound(Fade fade) {
        if (fade.sound != null) {
            fade.sound.release();
            fade.sound = null;
        }
    }

    // -- AutoMix: the new song's start and speed, the old song's sound

    private static void log(String format, Object... args) {
        android.util.Log.i("SculptPlayer", String.format(java.util.Locale.US, format, args));
    }

    private static Object exo(Object player) {
        try {
            return player.getClass().getField("player").get(player);
        } catch (Throwable e) {
            return null;
        }
    }

    private static void seek(Object player, long ms) {
        call(player, "seekTo", new Class<?>[]{long.class}, ms);
    }

    private static long position(Object player) {
        try {
            return ((Number) player.getClass().getMethod("getCurrentPosition").invoke(player)).longValue();
        } catch (Throwable e) {
            return -1;
        }
    }

    /** The speed the listener chose and the pitch the client set, read once from the new player. */
    private static void readSpeed(Fade fade) {
        try {
            Object params = exo(fade.in).getClass().getMethod("getPlaybackParameters").invoke(exo(fade.in));
            fade.userSpeed = params.getClass().getField("speed").getFloat(params);
            fade.pitch = params.getClass().getField("pitch").getFloat(params);
        } catch (Throwable ignored) {
        }
    }

    private static void speed(Fade fade, float rate) {
        try {
            Object exo = exo(fade.in);
            Object params = exo.getClass().getMethod("getPlaybackParameters").invoke(exo);
            Object next = params.getClass().getConstructor(float.class, float.class).newInstance(fade.userSpeed * rate, fade.pitch);
            for (Method m : exo.getClass().getMethods()) {
                if (m.getName().equals("setPlaybackParameters") && m.getParameterTypes().length == 1) {
                    m.invoke(exo, next);
                    break;
                }
            }
        } catch (Throwable e) {
            call(fade.in, "setPlaybackSpeed", new Class<?>[]{float.class}, fade.userSpeed * rate);
        }
        fade.rateNow = rate;
    }

    /**
     * The audio session of a player. The client's build strips ExoPlayer's getAudioSessionId() and its field, so the
     * player's own AudioTrack is looked up among the objects it holds (the renderers, their audio sink).
     */
    static int session(Object player) {
        Object exo = exo(player);
        if (exo == null) {
            return 0;
        }
        try {
            return ((Number) exo.getClass().getMethod("getAudioSessionId").invoke(exo)).intValue();
        } catch (Throwable ignored) {
        }
        java.util.ArrayDeque<Object[]> queue = new java.util.ArrayDeque<>();
        java.util.IdentityHashMap<Object, Boolean> seen = new java.util.IdentityHashMap<>();
        queue.add(new Object[]{exo, 0});
        seen.put(exo, true);
        while (!queue.isEmpty() && seen.size() < 4000) {
            Object[] item = queue.poll();
            Object obj = item[0];
            int depth = (Integer) item[1];
            if (obj instanceof android.media.AudioTrack) {
                try {
                    return ((android.media.AudioTrack) obj).getAudioSessionId();
                } catch (Throwable e) {
                    return 0;
                }
            }
            if (depth >= 7) {
                continue;
            }
            if (obj instanceof Object[]) {
                for (Object v : (Object[]) obj) {
                    if (v != null && !seen.containsKey(v)) {
                        seen.put(v, true);
                        queue.add(new Object[]{v, depth + 1});
                    }
                }
                continue;
            }
            for (Class<?> c = obj.getClass(); c != null && !c.getName().startsWith("java."); c = c.getSuperclass()) {
                for (Field f : c.getDeclaredFields()) {
                    Class<?> type = f.getType();
                    if (type.isPrimitive() || java.lang.reflect.Modifier.isStatic(f.getModifiers())) {
                        continue;
                    }
                    Object v;
                    try {
                        f.setAccessible(true);
                        v = f.get(obj);
                    } catch (Throwable e) {
                        continue;
                    }
                    if (v == null || seen.containsKey(v)) {
                        continue;
                    }
                    String name = v.getClass().getName();
                    // the client's build renames the player's classes: everything but the platform's own is walked
                    if (v instanceof android.media.AudioTrack || v instanceof Object[] && !(v instanceof String[])
                            || !(name.startsWith("java.") || name.startsWith("android.") || name.startsWith("kotlin.")
                            || name.startsWith("dalvik.") || name.startsWith("[") || v instanceof android.view.View)) {
                        seen.put(v, true);
                        queue.add(new Object[]{v, depth + 1});
                    }
                }
            }
        }
        return 0;
    }

    /** For a probe: the session the old player would get effects on, and how long finding it took. */
    public static String sessionOf(Object mc) {
        try {
            bind(mc);
            long t = SystemClock.elapsedRealtimeNanos();
            int session = session(audioPlayer.get(mc));
            return session + " in " + (SystemClock.elapsedRealtimeNanos() - t) / 1000 + " us";
        } catch (Throwable e) {
            return "failed: " + e;
        }
    }

    private static void outEffects(Fade fade) {
        try {
            int session = session(fade.out);
            log("automix: effect %d on the old song, session %d", fade.effect, session);
            if (session == 0) {
                return;
            }
            fade.sound = new Sound(fade.effect == EFFECT_ECHO ? Sound.ECHO : fade.effect == EFFECT_MUFFLED ? Sound.HIGHS
                    : Sound.BASS, session);
        } catch (Throwable ignored) {
        }
    }

    /** The old song's sound at wet (0..1): highs or bass taken away, or the echo switched on. */
    private static void shape(Fade fade, float wet) {
        if (Math.abs(wet - fade.wetNow) < 0.04f && wet < 1f) {
            return;
        }
        fade.wetNow = wet;
        fade.sound.wet(wet);
    }

    /** Where the fade stands on its curve (0..1) at time t (0..1). */
    private static float along(Fade fade, float t) {
        if (fade.curve == CURVE_S) {
            return t * t * (3 - 2 * t);
        }
        if (fade.curve == CURVE_CUT) {
            float u = Math.max(0f, Math.min(1f, (t - 0.35f) / 0.3f));
            return u * u * (3 - 2 * u);
        }
        return t;
    }

    /** The bass swap's switch (0..1): one quick step around the middle of the fade. */
    private static float swapAt(float t) {
        float u = Math.max(0f, Math.min(1f, (t - 0.45f) / 0.1f));
        return u * u * (3 - 2 * u);
    }

    /** The new song's bass held back (wet 1) until the swap. */
    private static void shapeIn(Fade fade, float wet) {
        if (!fade.inTried) {
            fade.inTried = true;
            try {
                int session = session(fade.in);
                if (session != 0) {
                    fade.inSound = new Sound(Sound.BASS, session);
                }
                log("automix: bass swap, new song's session %d", session);
            } catch (Throwable ignored) {
            }
        }
        if (fade.inSound == null || Math.abs(wet - fade.inWetNow) < 0.04f && wet > 0f && wet < 1f) {
            return;
        }
        fade.inWetNow = wet;
        fade.inSound.wet(wet);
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
            if (handler == null) {
                handler = new Handler(Looper.getMainLooper());
            }
            handler.postDelayed(TICK, STEP_MS);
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
            long elapsed = now - fade.start;
            float t = Math.min(1f, elapsed / (float) fade.ms);
            if (fade.in == null && current != null && current != fade.out && !fade.inDone) {
                fade.in = current; // the new song started late (it was still loading)
            }
            boolean finished = t >= 1f || paused;
            if (fade.leading && (paused || current != fade.out || t >= 0.95f)) {
                dropLead(fade, true); // paused, switched elsewhere, or the switch never came
                continue;
            }
            if (fade.in != null && !fade.inDone && !fade.seeked && (fade.in == current || fade.leading)) {
                fade.seeked = true;
                if (fade.inStart > 50) {
                    seek(fade.in, fade.inStart);
                }
                if (fade.leading) {
                    if (fade.rate != 1f || fade.userSpeed != 1f || fade.pitch != 1f) {
                        speed(fade, fade.rate); // the listener's speed and pitch, read from the old song
                    }
                } else if (fade.rate != 1f) {
                    readSpeed(fade);
                    speed(fade, fade.rate);
                }
                if (fade.planStart >= 0) {
                    log("automix: next song from %d ms at speed %.3f", fade.inStart, fade.rate);
                }
            }
            if (fade.out != null && fade.in != null && fade.seeked && fade.planStart >= 0 && !fade.aligned && !finished) {
                // The new song stays silent until it really plays (it loads for a moment); then its beat is put onto
                // the old one's and only after that it is heard: a seek while it is heard sounds like a stutter.
                long actual = position(fade.in);
                if (actual > fade.inStart + 20 || elapsed > 1500) {
                    fade.aligned = true;
                    fade.alignedAt = now;
                    long outPos = position(fade.out);
                    if (outPos >= 0 && actual >= 0) {
                        long target = fade.inStart + (long) ((outPos - fade.planStart) * fade.rate);
                        if (target > 0 && Math.abs(actual - target) > 25) {
                            seek(fade.in, target);
                        }
                        log("automix: beats lined up after %d ms, off by %d ms", elapsed, actual - target);
                    }
                }
            }
            if (fade.out != null) {
                if (finished) {
                    releaseSound(fade);
                    retire(fade.out);
                    fade.out = null;
                } else {
                    float a = along(fade, t);
                    float down = 1f + (fade.outGain - 1f) * Math.min(1f, t * 2f); // leveled in the first half
                    // under a lead the old player is still the client's: its volume follows the client's (focus, duck)
                    fade.outNow = (fade.leading ? level : fade.outFrom) * down * (float) Math.cos(a * Math.PI / 2);
                    volume(fade.out, fade.outNow);
                    if (fade.sound != null) {
                        shape(fade, fade.swap ? swapAt(t) : t * t * (3 - 2 * t));
                    }
                }
            }
            boolean speedDone = true;
            if (fade.in != null && !fade.inDone) {
                if (fade.in != current && !fade.leading) {
                    fade.inDone = true; // another song was chosen meanwhile: the client owns that one
                    releaseIn(fade);
                } else {
                    if (fade.swap && (fade.aligned || fade.planStart < 0) && !finished) {
                        shapeIn(fade, 1f - swapAt(t));
                    }
                    if (!finished) {
                        float gain = (float) Math.sin(along(fade, t) * Math.PI / 2) * fade.inGain;
                        if (fade.planStart >= 0) {
                            gain *= fade.aligned ? Math.min(1f, (now - fade.alignedAt) / 150f) : 0f;
                        }
                        volume(fade.in, level * gain);
                    } else if (!fade.volumeDone) {
                        if (fade.inSound != null) {
                            shapeIn(fade, 0f);
                            releaseIn(fade);
                        }
                        float back = paused ? 1f : Math.max(0f, Math.min(1f, (elapsed - fade.ms) / (float) RECOVERY));
                        float gain = fade.inGain + (1f - fade.inGain) * back * back * (3 - 2 * back);
                        if (back < 1f && fade.inGain < 1f) {
                            if (Math.abs(gain - fade.inGainNow) >= 0.003f) {
                                fade.inGainNow = gain;
                                volume(fade.in, level * gain);
                            }
                        } else {
                            fade.volumeDone = true; // the client's own volume from here (the speed may still recover)
                            restore = true;
                        }
                    }
                    if (fade.rateNow != 1f) {
                        float recovery = paused ? 1f : Math.max(0f, Math.min(1f, (elapsed - fade.ms) / (float) RECOVERY));
                        float smooth = recovery * recovery * (3 - 2 * recovery);
                        float rate = recovery >= 1f ? 1f : fade.rate + (1f - fade.rate) * smooth;
                        if (Math.abs(rate - fade.rateNow) >= 0.001f || rate == 1f) {
                            speed(fade, rate);
                        }
                        speedDone = fade.rateNow == 1f;
                        if (speedDone) {
                            log("automix: speed back to normal");
                        }
                    }
                    if (finished && speedDone && fade.volumeDone) {
                        fade.inDone = true;
                    }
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
