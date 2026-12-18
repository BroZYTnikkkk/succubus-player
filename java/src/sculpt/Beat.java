// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.SystemClock;
import android.util.Log;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * One pulse value for the whole player (0..1) that jumps on the music's hits and falls back between them: the
 * pulse and comet progress lines and the play button's halo breathe with it.
 *
 * The way of reading it follows the player pulse of Living Glass by @RnPlugins: the analyzer's own beat events
 * (stronger on a downbeat) kick it; each of the bass, mid and high levels gets its own onset detector (a fast
 * follower above a lagging one, against that band's usual rise) and the band that carries the song's rhythm is
 * trusted most; a slow floor follows the bass; for the first seconds of a song, while those detectors learn, a plain
 * bass and mid follower drives it instead.
 *
 * Unlike a RhythmTap.read call this does not take the analyzer's frames out of its queue: the client's rhythm
 * background reads that queue too and would lose them. The ring keeps a read frame's values until it is written
 * over, so the frames are looked at by their time, behind or after the queue's head.
 *
 * Static state, stepped once per frame however many views ask (level()).
 */
public final class Beat {
    private static final float SOLID_EDGE = 0.35f;
    private static final float[] FLUX_FLOOR = {0.008f, 0.008f, 0.01f};
    private static final float[] BAND_BIAS = {1f, 0.8f, 0.6f};
    private static final long LEAD_US = 40_000;  // RhythmTap.DISPLAY_LEAD_US
    private static final long MAX_AHEAD_US = 120_000;  // RhythmTap.MAX_EXTRAPOLATION_US
    private static final long STALE_US = 300_000;  // RhythmTap.STALE_EVENT_US

    private static Field current;
    private static Field fTime, fBass, fMid, fHigh, fEnergy, fBeat, fFlags, fHead, fCount, fPosition, fPositionAt,
            fPlaying, fSpeed;
    private static boolean broken;

    private static long lastStep;
    private static float out;
    private static long seenUs = Long.MIN_VALUE;  // the newest frame already counted
    private static Object seenTap;

    private static final float[] fast = new float[3];
    private static final float[] lag = new float[3];
    private static final float[] flux = {0.03f, 0.03f, 0.03f};
    private static final float[] act = new float[3];
    private static final float[] peak = new float[3];
    private static final float[] on = new float[3];
    private static final float[] weight = {1f, 1f, 1f};
    private static final float[] score = new float[3];
    private static float hitEnv, slowBass, slowMid, bassAvg, kick, kickClock, energyEnv, fixBass, fixMid, warm;

    // separate hits for views that react to each one (the pulse line): a count and the last one's strength
    private static int events;
    private static float eventStrength, sinceEvent = 1f, lastFire;
    private static boolean armed = true;
    private static final float EVENT_GAP = 0.09f;  // s: two hits closer than this are one

    // the frame's inputs
    private static float inBass, inMid, inHigh, inEnergy, inBeat;
    private static boolean inDownbeat;

    private Beat() {
    }

    /** The pulse now. Cheap to ask several times a frame: it steps once. */
    public static float level() {
        long now = SystemClock.uptimeMillis();
        long gap = now - lastStep;
        if (lastStep != 0 && gap < 4) {
            return out;
        }
        float dt = lastStep == 0 ? 0.016f : Math.min(0.1f, gap / 1000f);
        lastStep = now;
        step(read(), dt);
        return out;
    }

    /**
     * The pulse with its floor cut off: the bass keeps level() near a third between hits, so a view that should
     * jump on the hits and rest between them takes this.
     */
    public static float hit() {
        return Math.max(0f, (level() - 0.3f) / 0.7f);
    }

    /** How many hits so far: a view compares it with the count it saw last. Steps the pulse first. */
    public static int events() {
        level();
        return events;
    }

    /** The last hit's strength, 0..1. */
    public static float strength() {
        return eventStrength;
    }

    private static void fire(float strength) {
        events++;
        eventStrength = Math.min(1f, Math.max(0.25f, strength));
        sinceEvent = 0f;
        lastFire = strength;
        armed = false;
    }

    /** True while the pulse still moves: a view keeps asking for frames until it settles. */
    public static boolean moving() {
        return out > 0.001f || inEnergy > 0.001f;
    }

    private static Field fEnabled;
    private static Method setEnabled;
    private static long wokeAt, wokeLogAt;

    /**
     * The bars or the pulse are on the player, the music plays, and the client's analyzer is off (its updateRhythm
     * left it so, and nothing turns it on before the next song): it goes on again. Only while the player itself is
     * on screen, so it stays off under the tabs when power saving wants that.
     */
    static void wake() {
        long now = SystemClock.uptimeMillis();
        if (now - wokeAt < 1000 || now - Frame.shownAt > 500 || PlayHalo.paused()) {
            return;
        }
        listen(true);
    }

    /** The analyzer on or off; the popup asks too, with no player open. At most once a second, off at once. */
    static void listen(boolean on) {
        long now = SystemClock.uptimeMillis();
        if (on && now - wokeAt < 1000 || wokeAt > now) {
            return;
        }
        wokeAt = on ? now : 0;
        try {
            if (fEnabled == null) {
                Class<?> tap = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap", false, Beat.class.getClassLoader());
                setEnabled = tap.getMethod("setEnabled", boolean.class);
                fEnabled = field(tap, "enabled");
            }
            if (fEnabled.getBoolean(null) == on) {
                return;
            }
            setEnabled.invoke(null, on);
            if (on && now - Frame.shownAt < 500 && now - wokeLogAt > 30_000) {
                wokeLogAt = now;
                Log.i("SculptPlayer", "beat: the client's analyzer was off while the player showed the beat: on again");
            }
        } catch (Throwable ignored) {
            wokeAt = Long.MAX_VALUE / 2;  // a client without it: never again
        }
    }

    private static boolean resolve() {
        if (broken) {
            return false;
        }
        if (fTime != null) {
            return true;
        }
        try {
            Class<?> tap = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap", false, Beat.class.getClassLoader());
            current = field(tap, "current");
            fTime = field(tap, "frameTime");
            fBass = field(tap, "frameBass");
            fMid = field(tap, "frameMid");
            fHigh = field(tap, "frameHigh");
            fEnergy = field(tap, "frameEnergy");
            fBeat = field(tap, "frameBeat");
            fFlags = field(tap, "frameFlags");
            fHead = field(tap, "head");
            fCount = field(tap, "count");
            fPosition = field(tap, "positionUs");
            fPositionAt = field(tap, "positionAtNs");
            fPlaying = field(tap, "playing");
            fSpeed = field(tap, "speed");
            return true;
        } catch (Throwable error) {
            broken = true;  // a client without this analyzer (AyuGram's 13.1): no pulse rather than a failing frame
            fTime = null;
            return false;
        }
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    /** Fills the in* values from the frames played since the last look; false when there is no music to read. */
    private static boolean read() {
        inBeat = 0f;
        inDownbeat = false;
        if (!resolve()) {
            inBass = inMid = inHigh = inEnergy = 0f;
            return false;
        }
        wake();
        try {
            Object tap = current.get(null);
            if (tap == null || PlayHalo.paused()) {
                inBass = inMid = inHigh = inEnergy = 0f;
                return false;
            }
            long[] time = (long[]) fTime.get(tap);
            int capacity = time.length;
            long position = fPosition.getLong(tap);
            if (position == Long.MIN_VALUE + 1 || position < 0) {  // C.TIME_UNSET: nothing played yet
                inBass = inMid = inHigh = inEnergy = 0f;
                return false;
            }
            position += LEAD_US;
            if (fPlaying.getBoolean(tap)) {
                long since = (SystemClock.elapsedRealtimeNanos() - fPositionAt.getLong(tap)) / 1000;
                position += Math.min(MAX_AHEAD_US, (long) (since * fSpeed.getFloat(tap)));
            }
            if (tap != seenTap || position < seenUs - 1_000_000) {  // another song or a seek back
                seenTap = tap;
                seenUs = Long.MIN_VALUE;
                reset();
            }
            int head = fHead.getInt(tap);
            int count = fCount.getInt(tap);
            float[] bass = (float[]) fBass.get(tap);
            float[] mid = (float[]) fMid.get(tap);
            float[] high = (float[]) fHigh.get(tap);
            float[] energy = (float[]) fEnergy.get(tap);
            float[] beat = (float[]) fBeat.get(tap);
            byte[] flags = (byte[]) fFlags.get(tap);
            // from the newest frame written back over the ring: the read ones behind the head keep their values
            int newest = ((head + count - 1) % capacity + capacity) % capacity;
            long newestSeen = seenUs;
            boolean levels = false;
            for (int k = 0, i = newest; k < capacity; k++, i = (i - 1 + capacity) % capacity) {
                long t = time[i];
                if (t <= seenUs || t == 0) {
                    break;
                }
                if (t > position) {
                    continue;  // not heard yet
                }
                if (!levels) {
                    inBass = bass[i];
                    inMid = mid[i];
                    inHigh = high[i];
                    inEnergy = energy[i];
                    levels = true;
                }
                if (position - t <= STALE_US) {
                    inBeat = Math.max(inBeat, beat[i]);
                    inDownbeat |= (flags[i] & 1) != 0;
                }
                newestSeen = Math.max(newestSeen, t);
            }
            seenUs = newestSeen;
            return true;
        } catch (Throwable error) {
            broken = true;
            inBass = inMid = inHigh = inEnergy = 0f;
            return false;
        }
    }

    private static void reset() {
        for (int i = 0; i < 3; i++) {
            fast[i] = lag[i] = act[i] = peak[i] = 0f;
            flux[i] = 0.03f;
            weight[i] = 1f;
        }
        hitEnv = slowMid = fixMid = fixBass = 0f;
        warm = 0f;
    }

    private static float smooth(float from, float to, float x) {
        float t = Math.max(0f, Math.min(1f, (x - from) / (to - from)));
        return t * t * (3f - 2f * t);
    }

    private static float ease(float dt, float tau) {
        return 1f - (float) Math.exp(-dt / tau);
    }

    /** A band's onset: how far its fast follower stands above its lagging one, against its usual rise. */
    private static float onset(int i, float level, float dt) {
        fast[i] += (level - fast[i]) * ease(dt, level > fast[i] ? 0.015f : 0.09f);
        lag[i] += (fast[i] - lag[i]) * ease(dt, 0.06f);
        float rise = Math.max(0f, fast[i] - lag[i]);
        flux[i] += (rise - flux[i]) * ease(dt, 2f);
        return smooth(1.8f, 4.5f, rise / (flux[i] + FLUX_FLOOR[i]));
    }

    private static void step(boolean music, float dt) {
        kickClock += dt;
        sinceEvent += dt;
        if (music && inBeat >= 0.25f && kickClock >= 0.2f) {
            kick = Math.max(kick, (inDownbeat ? 0.9f : 0.6f) * Math.min(1f, inBeat / 0.7f));
            kickClock = 0f;
            if (sinceEvent >= EVENT_GAP) {
                fire((inDownbeat ? 1f : 0.75f) * Math.min(1f, inBeat / 0.7f));
            }
        }
        energyEnv += (inEnergy - energyEnv) * ease(dt, inEnergy > energyEnv ? 0.15f : 0.4f);
        on[0] = onset(0, inBass, dt);
        on[1] = onset(1, inMid, dt);
        on[2] = onset(2, inHigh, dt);
        float actDecay = (float) Math.exp(-dt / 2.5f);
        float peakDecay = (float) Math.exp(-dt / 3f);
        float best = 0f;
        for (int i = 0; i < 3; i++) {
            act[i] = Math.max(act[i] * actDecay, on[i]);
            peak[i] = Math.max(peak[i] * peakDecay, on[i]);
            on[i] = Math.min(1f, on[i] / Math.max(peak[i], SOLID_EDGE));
            score[i] = act[i] * BAND_BIAS[i];
            best = Math.max(best, score[i]);
        }
        float hit = 0f;
        for (int i = 0; i < 3; i++) {
            // the band that has been carrying the rhythm counts fully, the others barely
            weight[i] = best < 0.05f ? 1f : smooth(0.55f, 0.9f, score[i] / best) * 0.88f + 0.12f;
            hit = Math.max(hit, on[i] * weight[i]);
        }
        hitEnv = Math.max(hitEnv * (float) Math.exp(-dt / 0.14f), hit);
        // a hit of its own each time the onsets rise again after falling back, even while the pulse is still high
        if (!armed && hit < Math.max(0.1f, lastFire * 0.55f)) {
            armed = true;
        }
        if (music && armed && hit > 0.2f && sinceEvent >= EVENT_GAP) {
            fire(hit);
        }
        float slow = ease(dt, 0.25f);
        slowBass += (fast[0] - slowBass) * slow;
        slowMid += (fast[1] - slowMid) * slow;
        bassAvg += (fast[0] - bassAvg) * ease(dt, 2f);
        float floor = slowBass * (1f - Math.min(1f, bassAvg) * 0.6f) * SOLID_EDGE + slowMid * 0.12f * weight[1];
        kick *= (float) Math.exp(-dt / 0.18f);
        if (kick < 0.001f) {
            kick = 0f;
        }
        float smart = hitEnv * 0.75f + floor + kick * 0.55f + energyEnv * 0.08f;
        fixBass += (inBass - fixBass) * ease(dt, inBass > fixBass ? 0.04f : 0.18f);
        fixMid += (inMid - fixMid) * ease(dt, inMid > fixMid ? 0.05f : 0.22f);
        float bassHit = smooth(0.2f, 0.85f, fixBass);
        float plain = bassHit * 0.6f + smooth(0.25f, 0.9f, fixMid) * 0.2f * (1f - bassHit * 0.75f) + kick * 0.5f
                + energyEnv * 0.08f;
        if (inEnergy > 0.04f || inBass > 0.08f) {
            warm = Math.min(1f, warm + dt / 3f);  // the onset detectors have learned the song after some 3 s
        }
        float learned = smooth(0f, 1f, warm);
        float target = plain + (smart - plain) * learned;
        boolean snap = (hitEnv > 0.25f && learned > 0.5f) || kick > 0.3f;
        out += (target - out) * ease(dt, target > out ? (snap ? 0.018f : 0.08f) : 0.15f);
        if (out < 0.001f && target < 0.001f) {
            out = 0f;
        }
        out = Math.min(1f, out);
    }
}
