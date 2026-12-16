// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.Locale;

/**
 * A song's passport: the whole song is decoded once (mono, 11025 Hz, as AutoMix hears it) and what AutoMix and the
 * endless playlist need is kept: the tempo of the whole song, the beat of its first 24 s and of its end (in AutoMix.analyze's
 * own format), how loud it is, how busy (onsets per second), where its sound starts and ends, where its body starts
 * and its outro begins, and its loudness and onset strength second by second. Nothing of the samples is kept while
 * decoding: they are folded into frames as they come. Called from the plugin's background thread only.
 */
public final class Passport {
    private Passport() {
    }

    static final int RATE = AutoMix.RATE;
    static final int HOP = AutoMix.HOP;
    static final int HALF = RATE / 2; // samples in one loudness step
    static final double LONGEST = 20 * 60; // longer files (mixes, podcasts) get no passport
    static final double INTRO = 24; // seconds of the start whose beat is kept
    static final double OUTRO = 32, OUTRO_EARLY = 8; // as transitions.py: the end's beat before its last 8 s
    static final String CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"; // 64 levels

    /** A growing array of doubles. */
    static final class Doubles {
        double[] values = new double[4096];
        int size;

        void add(double v) {
            if (size == values.length) {
                values = Arrays.copyOf(values, size * 2);
            }
            values[size++] = v;
        }

        double[] array() {
            return Arrays.copyOf(values, size);
        }
    }

    /** The samples folded into HOP frames (onset strength and energy, as AutoMix.grid) and half-second loudness. */
    static final class Fold {
        final Doubles onset = new Doubles(), energy = new Doubles(), level = new Doubles();
        double low, mid, prevLow, prevMid, prevHigh;
        double loE, midE, hiE, en, half;
        int inFrame, inHalf;
        long count;

        void add(float sample) {
            double value = sample;
            low += 0.075 * (value - low);
            mid += 0.45 * (value - mid);
            loE += low * low;
            double d = mid - low;
            midE += d * d;
            double h = value - mid;
            hiE += h * h;
            double square = value * value;
            en += square;
            half += square;
            count++;
            if (++inFrame == HOP) {
                energy.add(en / HOP);
                double lo = Math.log(1 + loE * 100 / HOP);
                double mi = Math.log(1 + midE * 100 / HOP);
                double hi = Math.log(1 + hiE * 100 / HOP);
                onset.add(Math.max(0, lo - prevLow) + Math.max(0, mi - prevMid) + 0.5 * Math.max(0, hi - prevHigh));
                prevLow = lo;
                prevMid = mi;
                prevHigh = hi;
                loE = midE = hiE = en = 0;
                inFrame = 0;
            }
            if (++inHalf == HALF) {
                level.add(half / HALF);
                half = 0;
                inHalf = 0;
            }
        }
    }

    /**
     * The passport of the song at path as JSON text, "" when it cannot be read. pauseMs: a rest after every 10 s of the
     * song decoded, so a long run of passports stays cool. The thread runs at background priority meanwhile.
     */
    public static String analyze(String path, int pauseMs) {
        int tid = android.os.Process.myTid();
        int priority = 0;
        try {
            priority = android.os.Process.getThreadPriority(tid);
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND);
        } catch (Throwable ignored) {
        }
        try {
            return run(path, pauseMs);
        } catch (Throwable e) {
            return "";
        } finally {
            try {
                android.os.Process.setThreadPriority(priority);
            } catch (Throwable ignored) {
            }
        }
    }

    static String run(String path, int pauseMs) throws Exception {
        long started = System.currentTimeMillis();
        Fold fold = new Fold();
        double[] length = new double[1];
        int status = decode(path, fold, pauseMs, length);
        if (status == 1) {
            return String.format(Locale.US, "{\"v\":1,\"long\":1,\"dur\":%.1f}", length[0]);
        }
        if (status != 0 || fold.count < RATE * 5) {
            return "";
        }
        double fps = RATE / (double) HOP;
        double duration = fold.count / (double) RATE;
        double[] onset = fold.onset.array(), energy = fold.energy.array(), level = fold.level.array();
        int frames = onset.length;

        // the start and the end in AutoMix.analyze's format: "bpm phase confidence firstSound offset fadeStart lastSound"
        int introFrames = Math.min(frames, (int) (INTRO * fps));
        double[] introGrid = AutoMix.gridOf(onset, energy, 0, introFrames);
        int introHalves = Math.min(level.length, (int) (INTRO * 2));
        double[] introTail = AutoMix.tailOf(Arrays.copyOf(level, introHalves), introHalves / 2.0);
        String intro = window(introGrid, 0, introTail);

        double outroStart = Math.max(0, Math.floor((duration - OUTRO) * 2) / 2); // on a loudness step
        int outroFrom = (int) (outroStart * fps);
        int outroTo = Math.min(frames, outroFrom + (int) ((OUTRO - OUTRO_EARLY) * fps));
        double[] outroGrid = AutoMix.gridOf(onset, energy, outroFrom, outroTo);
        int outroHalf = Math.min(level.length, (int) (outroStart * 2));
        double[] outroTail = AutoMix.tailOf(Arrays.copyOfRange(level, outroHalf, level.length),
                (level.length - outroHalf) / 2.0);
        String outro = window(outroGrid, outroStart, outroTail);


        // loudness: the mean of the half-seconds that are heard (-70 dB) and not far under the rest (-10 dB)
        double gate = 0;
        int gated = 0;
        for (double l : level) {
            if (l > 1e-7) {
                gate += l;
                gated++;
            }
        }
        double loud = -70, range = 0;
        double loudLinear = 0;
        double[] heard = new double[0];
        if (gated > 0) {
            double relative = gate / gated * 0.1;
            Doubles kept = new Doubles();
            for (double l : level) {
                if (l > 1e-7 && l >= relative) {
                    kept.add(l);
                }
            }
            heard = kept.array();
            double sum = 0;
            for (double l : heard) {
                sum += l;
            }
            loudLinear = sum / Math.max(1, heard.length);
            loud = db(loudLinear);
            double[] sorted = heard.clone();
            Arrays.sort(sorted);
            if (sorted.length > 4) {
                range = db(sorted[(int) (sorted.length * 0.95)]) - db(sorted[(int) (sorted.length * 0.10)]);
            }
        }

        // where the sound starts and ends, where the body starts (-6 dB under the song) and the outro begins
        double first = 0, last = duration, body = 0, outroAt = duration;
        double heardFloor = loudLinear * 0.001; // -30 dB under the song
        double full = loudLinear * 0.25;
        for (int i = 0; i < level.length; i++) {
            if (level[i] > heardFloor) {
                first = i * 0.5;
                break;
            }
        }
        for (int i = level.length - 1; i >= 0; i--) {
            if (level[i] > heardFloor) {
                last = Math.min(duration, (i + 1) * 0.5);
                break;
            }
        }
        for (int i = 0; i < level.length; i++) {
            if (level[i] >= full) {
                body = i * 0.5;
                break;
            }
        }
        for (int i = level.length - 1; i >= 0; i--) {
            if (level[i] >= full) {
                outroAt = Math.min(duration, (i + 1) * 0.5);
                break;
            }
        }

        double[] tempo = tempo(onset, energy, body, outroAt, duration);

        // how busy: onset peaks per second over the heard part: above the mean by one deviation, 0.1 s apart at least
        int a = Math.max(0, (int) (first * fps)), b = Math.min(frames, (int) (last * fps));
        double mean = 0, deviation = 0;
        for (int i = a; i < b; i++) {
            mean += onset[i];
        }
        mean /= Math.max(1, b - a);
        for (int i = a; i < b; i++) {
            deviation += (onset[i] - mean) * (onset[i] - mean);
        }
        deviation = Math.sqrt(deviation / Math.max(1, b - a));
        double peakFloor = mean + deviation;
        int gap = (int) Math.round(fps * 0.1);
        int hits = 0, lastHit = -gap;
        for (int i = Math.max(1, a); i < b - 1; i++) {
            if (onset[i] > peakFloor && onset[i] >= onset[i - 1] && onset[i] > onset[i + 1] && i - lastHit >= gap) {
                hits++;
                lastHit = i;
            }
        }
        double rate = hits / Math.max(1, last - first);
        double[] sortedOnset = onset.clone();
        Arrays.sort(sortedOnset);

        // second by second: loudness under the loudest second (1 dB a level), onset strength under the song's 95th percentile
        int seconds = level.length / 2;
        double topLevel = 1e-12;
        for (int s = 0; s < seconds; s++) {
            topLevel = Math.max(topLevel, (level[2 * s] + level[2 * s + 1]) / 2);
        }
        StringBuilder curve = new StringBuilder(seconds);
        StringBuilder flux = new StringBuilder(seconds);
        double top = Math.max(1e-6, sortedOnset[(int) (sortedOnset.length * 0.95)]);
        int perSecond = (int) Math.round(fps);
        for (int s = 0; s < seconds; s++) {
            double l = (level[2 * s] + level[2 * s + 1]) / 2;
            int dbUnder = (int) Math.round(-db(Math.max(l, 1e-12) / topLevel));
            curve.append(CODE.charAt(63 - Math.max(0, Math.min(63, dbUnder))));
            double sum = 0;
            int n = 0;
            for (int i = s * perSecond; i < Math.min(frames, (s + 1) * perSecond); i++) {
                sum += onset[i];
                n++;
            }
            double average = n > 0 ? sum / n : 0;
            flux.append(CODE.charAt(Math.max(0, Math.min(63, (int) Math.round(average / top * 63)))));
        }

        return String.format(Locale.US,
                "{\"v\":1,\"dur\":%.2f,\"bpm\":%.2f,\"conf\":%.3f,\"agree\":%.2f,\"intro\":\"%s\",\"outro\":\"%s\","
                        + "\"first\":%.1f,\"last\":%.1f,\"body\":%.1f,\"outro_at\":%.1f,\"loud\":%.2f,\"range\":%.2f,"
                        + "\"hits\":%.3f,\"curve\":\"%s\",\"flux\":\"%s\",\"ms\":%d}",
                duration, tempo[0], tempo[1], tempo[2], intro, outro, first, last, body, outroAt, loud, range,
                rate, curve, flux, System.currentTimeMillis() - started);
    }

    /**
     * The song's tempo from 20 s windows over its main part: each window's beat folded into 80-160 BPM, then the
     * tempo most windows agree on (within 2 %), weighted by how sure each was. {bpm, mean confidence of those
     * windows, the share of windows that agree}; {0, 0, 0} with no pulse.
     */
    static double[] tempo(double[] onset, double[] energy, double from, double to, double duration) {
        double fps = RATE / (double) HOP;
        if (to - from < 30) {
            from = 0;
            to = duration;
        }
        int size = (int) (20 * fps);
        java.util.ArrayList<double[]> found = new java.util.ArrayList<>();
        for (int start = (int) (from * fps); start + size <= Math.min(onset.length, (int) (to * fps)); start += size) {
            double[] grid = AutoMix.gridOf(onset, energy, start, start + size);
            double bpm = grid[0];
            if (bpm <= 0 || grid[2] <= 0) {
                continue;
            }
            while (bpm < 80) {
                bpm *= 2;
            }
            while (bpm >= 160) {
                bpm /= 2;
            }
            found.add(new double[]{bpm, grid[2]});
        }
        if (found.isEmpty()) {
            return new double[]{0, 0, 0};
        }
        double best = 0, bestWeight = -1;
        for (double[] candidate : found) {
            double weight = 0;
            for (double[] other : found) {
                if (Math.abs(other[0] / candidate[0] - 1) <= 0.02) {
                    weight += other[1];
                }
            }
            if (weight > bestWeight) {
                bestWeight = weight;
                best = candidate[0];
            }
        }
        double sum = 0, sure = 0;
        int agree = 0;
        for (double[] other : found) {
            if (Math.abs(other[0] / best - 1) <= 0.02) {
                sum += other[0] * other[1];
                sure += other[1];
                agree++;
            }
        }
        return new double[]{sum / sure, sure / agree, agree / (double) found.size()};
    }

    static String window(double[] grid, double offset, double[] tail) {
        return String.format(Locale.US, "%.4f %.4f %.4f %.4f %.4f %.4f %.4f",
                grid[0], grid[1], grid[2], grid[3], offset, tail[0], tail[1]);
    }

    static double db(double meanSquare) {
        return 10 * Math.log10(Math.max(1e-12, meanSquare));
    }

    /** Decodes the whole file into fold. 0: done, 1: too long, 2: cannot be read. length[0]: the file's seconds. */
    static int decode(String path, Fold fold, int pauseMs, double[] length) {
        MediaExtractor extractor = new MediaExtractor();
        MediaCodec codec = null;
        try {
            extractor.setDataSource(path);
            int track = -1;
            MediaFormat format = null;
            for (int i = 0; i < extractor.getTrackCount(); i++) {
                MediaFormat f = extractor.getTrackFormat(i);
                String mime = f.getString(MediaFormat.KEY_MIME);
                if (mime != null && mime.startsWith("audio/")) {
                    track = i;
                    format = f;
                    break;
                }
            }
            if (track < 0) {
                return 2;
            }
            if (format.containsKey(MediaFormat.KEY_DURATION)) {
                length[0] = format.getLong(MediaFormat.KEY_DURATION) / 1e6;
                if (length[0] > LONGEST) {
                    return 1;
                }
            }
            extractor.selectTrack(track);
            String mime = format.getString(MediaFormat.KEY_MIME);
            int sampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE);
            int channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
            int encoding = 2; // AudioFormat.ENCODING_PCM_16BIT
            codec = MediaCodec.createDecoderByType(mime);
            codec.configure(format, null, null, 0);
            codec.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            long cap = (long) (LONGEST * RATE);
            long restEvery = RATE * 10L, nextRest = restEvery;
            double carry = 0.0;
            boolean inputDone = false;
            long deadline = System.currentTimeMillis() + 240000;
            while (fold.count < cap) {
                if (System.currentTimeMillis() > deadline) {
                    return 2;
                }
                boolean moved = false;
                while (!inputDone) {
                    int in = codec.dequeueInputBuffer(0);
                    if (in < 0) {
                        break;
                    }
                    moved = true;
                    ByteBuffer buffer = codec.getInputBuffer(in);
                    int size = extractor.readSampleData(buffer, 0);
                    if (size < 0) {
                        codec.queueInputBuffer(in, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        inputDone = true;
                    } else {
                        codec.queueInputBuffer(in, 0, size, extractor.getSampleTime(), 0);
                        extractor.advance();
                    }
                }
                int index = codec.dequeueOutputBuffer(info, moved ? 0 : 5000);
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat f = codec.getOutputFormat();
                    sampleRate = f.getInteger(MediaFormat.KEY_SAMPLE_RATE);
                    channels = f.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
                    if (f.containsKey("pcm-encoding")) {
                        encoding = f.getInteger("pcm-encoding");
                    }
                    continue;
                }
                if (index < 0) {
                    continue;
                }
                if (info.size > 0) {
                    ByteBuffer buffer = codec.getOutputBuffer(index);
                    buffer.position(info.offset);
                    buffer.limit(info.offset + info.size);
                    ByteBuffer pcm = buffer.slice().order(ByteOrder.nativeOrder());
                    boolean floats = encoding == 4; // ENCODING_PCM_FLOAT
                    int frames = info.size / ((floats ? 4 : 2) * Math.max(1, channels));
                    double step = sampleRate / (double) RATE;
                    double i = carry;
                    while (i < frames) {
                        int frame = (int) i * channels;
                        float value;
                        if (floats) {
                            value = pcm.getFloat(frame * 4);
                            if (channels >= 2) {
                                value = (value + pcm.getFloat((frame + 1) * 4)) * 0.5f;
                            }
                        } else {
                            value = pcm.getShort(frame * 2) / 32768f;
                            if (channels >= 2) {
                                value = (value + pcm.getShort((frame + 1) * 2) / 32768f) * 0.5f;
                            }
                        }
                        fold.add(value);
                        i += step;
                    }
                    carry = i - frames;
                }
                codec.releaseOutputBuffer(index, false);
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                    break;
                }
                if (pauseMs > 0 && fold.count >= nextRest) {
                    nextRest += restEvery;
                    Thread.sleep(pauseMs);
                }
            }
            if (fold.count >= cap) {
                length[0] = Math.max(length[0], LONGEST + 1);
                return 1;
            }
            return 0;
        } catch (Throwable e) {
            return 2;
        } finally {
            try {
                if (codec != null) {
                    codec.stop();
                    codec.release();
                }
            } catch (Throwable ignored) {
            }
            try {
                extractor.release();
            } catch (Throwable ignored) {
            }
        }
    }
}
