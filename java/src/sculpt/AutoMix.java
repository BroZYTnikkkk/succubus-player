// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
// A port of Mornye's automix_analysis.dart (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only),
// by way of Mornye Player's automix.py.
package sculpt;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Locale;

/**
 * AutoMix analysis: a short window of a song is decoded to mono at 11025 Hz and its beat grid is found (onset
 * strength, autocorrelation for the tempo, then the phase), following DAFx-09 "Real-time beat-synchronous analysis
 * of musical audio" as Mornye does. Called from the plugin's background thread, once per song near its end and once
 * for the start of the next one; never on the UI thread.
 */
public final class AutoMix {
    private AutoMix() {
    }

    static final int RATE = 11025;
    static final int HOP = 128;

    /**
     * Decodes lengthS seconds of path from offsetS; the beat grid is found in the first beatS of them, the end of the
     * sound in all of them. Returns "bpm phase confidence firstSound offset fadeStart lastSound" (seconds; all but
     * offset inside the window, offset where it really started; fadeStart where the sound starts going down for
     * good, lastSound where it is gone), or "" on failure.
     */
    public static String analyze(String path, double offsetS, double lengthS, double beatS) {
        double[] offset = new double[1];
        float[] samples = decode(path, offsetS, lengthS, offset);
        if (samples == null) {
            return "";
        }
        int beatCount = Math.min(samples.length, (int) (beatS * RATE));
        float[] beat = samples;
        if (beatCount < samples.length) {
            beat = new float[beatCount];
            System.arraycopy(samples, 0, beat, 0, beatCount);
        }
        double[] grid = grid(beat);
        double[] tail = tail(samples);
        return String.format(Locale.US, "%.4f %.4f %.4f %.4f %.4f %.4f %.4f",
                grid[0], grid[1], grid[2], grid[3], offset[0], tail[0], tail[1]);
    }

    /**
     * Where a song's end starts to go quiet and where it is quiet: loudness in half-second steps against the loud
     * part of the window (its 75th percentile). {fadeStart, lastSound} in seconds; the window's end when it stays loud.
     */
    static double[] tail(float[] samples) {
        int step = RATE / 2;
        int count = samples.length / step;
        double[] level = new double[count];
        for (int i = 0; i < count; i++) {
            double sum = 0;
            for (int j = i * step; j < (i + 1) * step; j++) {
                sum += samples[j] * samples[j];
            }
            level[i] = sum / step;
        }
        return tailOf(level, samples.length / (double) RATE);
    }

    /** tail() on loudness already measured in half-second steps (mean square); end: the window's length in seconds. */
    static double[] tailOf(double[] level, double end) {
        int count = level.length;
        if (count < 4) {
            return new double[]{end, end};
        }
        double[] sorted = level.clone();
        java.util.Arrays.sort(sorted);
        double loud = sorted[(int) (count * 0.75)];
        if (loud <= 0) {
            return new double[]{0, 0};
        }
        int last = -1;
        for (int i = count - 1; i >= 0; i--) {
            if (level[i] >= loud * 0.03) { // -15 dB: still heard
                last = i;
                break;
            }
        }
        if (last < 0) {
            return new double[]{0, 0};
        }
        int fade = last;
        for (int i = last; i >= 0; i--) {
            if (level[i] >= loud * 0.5) { // -3 dB: still full
                fade = i;
                break;
            }
        }
        return new double[]{Math.min(end, (fade + 1) * 0.5), Math.min(end, (last + 1) * 0.5)};
    }

    static float[] decode(String path, double offsetS, double lengthS, double[] actualOffset) {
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
                return null;
            }
            extractor.selectTrack(track);
            String mime = format.getString(MediaFormat.KEY_MIME);
            int sampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE);
            int channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
            int encoding = 2; // AudioFormat.ENCODING_PCM_16BIT
            long startUs = (long) (Math.max(0.0, offsetS) * 1e6);
            long endUs = startUs + (long) (lengthS * 1e6);
            extractor.seekTo(startUs, MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
            codec = MediaCodec.createDecoderByType(mime);
            codec.configure(format, null, null, 0);
            codec.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            int wanted = (int) (lengthS * RATE);
            float[] out = new float[wanted];
            int count = 0;
            double carry = 0.0;
            long firstPts = -1;
            boolean inputDone = false;
            long deadline = System.currentTimeMillis() + 25000;
            while (System.currentTimeMillis() < deadline && count < wanted) {
                if (!inputDone) {
                    int in = codec.dequeueInputBuffer(10000);
                    if (in >= 0) {
                        ByteBuffer buffer = codec.getInputBuffer(in);
                        int size = extractor.readSampleData(buffer, 0);
                        if (size < 0 || extractor.getSampleTime() > endUs) {
                            codec.queueInputBuffer(in, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputDone = true;
                        } else {
                            codec.queueInputBuffer(in, 0, size, extractor.getSampleTime(), 0);
                            extractor.advance();
                        }
                    }
                }
                int index = codec.dequeueOutputBuffer(info, 10000);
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
                if (info.size > 0 && info.presentationTimeUs >= startUs - 50000) {
                    if (firstPts < 0) {
                        firstPts = info.presentationTimeUs;
                    }
                    ByteBuffer buffer = codec.getOutputBuffer(index);
                    buffer.position(info.offset);
                    buffer.limit(info.offset + info.size);
                    ByteBuffer pcm = buffer.slice().order(ByteOrder.nativeOrder());
                    boolean floats = encoding == 4; // ENCODING_PCM_FLOAT
                    int frames = info.size / ((floats ? 4 : 2) * Math.max(1, channels));
                    double step = sampleRate / (double) RATE;
                    double i = carry;
                    while (i < frames && count < wanted) {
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
                        out[count++] = value;
                        i += step;
                    }
                    carry = i - frames;
                }
                codec.releaseOutputBuffer(index, false);
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                    break;
                }
            }
            actualOffset[0] = firstPts >= 0 ? firstPts / 1e6 : offsetS;
            if (count < wanted) {
                float[] cut = new float[count];
                System.arraycopy(out, 0, cut, 0, count);
                return cut;
            }
            return out;
        } catch (Throwable e) {
            return null;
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

    /** {bpm, phase s, confidence, first sound s}; bpm 0 when no pulse was found. */
    static double[] grid(float[] samples) {
        int frames = samples.length / HOP;
        if (frames < RATE / (double) HOP * 6) {
            return new double[]{0, 0, 0, 0};
        }
        double[] onset = new double[frames];
        double[] energy = new double[frames];
        double low = 0, mid = 0, prevLow = 0, prevMid = 0, prevHigh = 0;
        for (int frame = 0; frame < frames; frame++) {
            double loE = 0, midE = 0, hiE = 0, en = 0;
            int base = frame * HOP;
            for (int i = base; i < base + HOP; i++) {
                double value = samples[i];
                low += 0.075 * (value - low);
                mid += 0.45 * (value - mid);
                loE += low * low;
                double d = mid - low;
                midE += d * d;
                double h = value - mid;
                hiE += h * h;
                en += value * value;
            }
            energy[frame] = en / HOP;
            double lo = Math.log(1 + loE * 100 / HOP);
            double mi = Math.log(1 + midE * 100 / HOP);
            double hi = Math.log(1 + hiE * 100 / HOP);
            onset[frame] = Math.max(0, lo - prevLow) + Math.max(0, mi - prevMid) + 0.5 * Math.max(0, hi - prevHigh);
            prevLow = lo;
            prevMid = mi;
            prevHigh = hi;
        }
        return gridOf(onset, energy, 0, frames);
    }

    /**
     * grid() on onset strength and energy already measured in HOP frames, over frames [from, to); the phase and the
     * first sound are in seconds from `from`.
     */
    static double[] gridOf(double[] onsetAll, double[] energyAll, int from, int to) {
        double fps = RATE / (double) HOP;
        int frames = to - from;
        if (frames < fps * 6) {
            return new double[]{0, 0, 0, 0};
        }
        double[] onset = new double[frames];
        double[] energy = new double[frames];
        System.arraycopy(onsetAll, from, onset, 0, frames);
        System.arraycopy(energyAll, from, energy, 0, frames);
        double peak = 0;
        for (double e : energy) {
            peak = Math.max(peak, e);
        }
        if (peak < 0.00001) {
            return new double[]{0, 0, 0, 0};
        }
        double threshold = Math.max(0.00001, peak * 0.0001);
        int firstAudible = 0;
        for (int i = 0; i < frames; i++) {
            if (energy[i] > threshold) {
                firstAudible = i;
                break;
            }
        }
        double firstSound = firstAudible / fps;

        // slow volume changes and steady noise are taken away before looking for the pulse
        double[] prefix = new double[frames + 1];
        for (int i = 0; i < frames; i++) {
            prefix[i + 1] = prefix[i] + onset[i];
        }
        double total = 0;
        double[] flat = new double[frames];
        for (int i = 0; i < frames; i++) {
            int b = Math.max(0, i - 8), e = Math.min(frames, i + 9);
            double v = Math.max(0, onset[i] - (prefix[e] - prefix[b]) / (e - b));
            flat[i] = v;
            total += v * v;
        }
        if (total < 0.000001) {
            return new double[]{0, 0, 0, firstSound};
        }
        // against nearby onset energy, with a floor for the whole window
        double[] power = new double[frames + 1];
        for (int i = 0; i < frames; i++) {
            power[i + 1] = power[i] + flat[i] * flat[i];
        }
        double floor = total / frames * 0.01;
        final double[] norm = new double[frames];
        for (int i = 0; i < frames; i++) {
            int b = Math.max(0, i - 43), e = Math.min(frames, i + 44);
            double local = (power[e] - power[b]) / (e - b);
            norm[i] = Math.min(6.0, flat[i] / Math.sqrt(Math.max(floor, local)));
        }

        double bestBpm = 0, bestScore = 0;
        for (double bpm = 60; bpm <= 180; bpm += 0.5) {
            double score = weighted(norm, fps, bpm);
            if (score > bestScore) {
                bestScore = score;
                bestBpm = bpm;
            }
        }
        if (bestBpm == 0) {
            return new double[]{0, 0, 0, firstSound};
        }
        double coarse = bestBpm;
        for (int step = -25; step <= 25; step++) {
            double candidate = coarse + step * 0.02;
            if (candidate < 60 || candidate > 180 || step == 0) {
                continue;
            }
            double score = weighted(norm, fps, candidate);
            if (score > bestScore) {
                bestScore = score;
                bestBpm = candidate;
            }
        }

        double period = fps * 60 / bestBpm;
        double bestPhase = 0, phaseScore = 0;
        for (double phase = 0; phase < period; phase += 0.5) {
            double score = 0;
            int count = 0;
            for (double beat = phase; beat < frames - 1; beat += period) {
                score += norm[(int) Math.round(beat)];
                count++;
            }
            score /= Math.max(1, count);
            if (score > phaseScore) {
                phaseScore = score;
                bestPhase = phase;
            }
        }
        int hits = 0, beats = 0;
        for (double beat = bestPhase; beat < frames - 2; beat += period) {
            int i = (int) Math.round(beat);
            double near = Math.max(norm[i], Math.max(norm[Math.max(0, i - 1)], norm[i + 1]));
            if (near >= phaseScore * 0.3) {
                hits++;
            }
            beats++;
        }
        double coverage = hits / (double) Math.max(1, beats);
        return new double[]{bestBpm, bestPhase / fps, Math.min(bestScore, coverage), firstSound};
    }

    private static double weighted(double[] onset, double fps, double bpm) {
        double score = correlation(onset, fps * 60 / bpm);
        double x = (bpm - 120) / 45;
        return score * (0.96 + 0.04 * Math.exp(-(x * x)));
    }

    private static double correlation(double[] onset, double lag) {
        int frames = onset.length;
        int last = frames - 1;
        double dot = 0, left = 0, right = 0;
        for (int i = (int) Math.ceil(lag); i < frames; i++) {
            double source = i - lag;
            int j = (int) source;
            double fraction = source - j;
            int k = j + 1 < last ? j + 1 : last;
            double delayed = onset[j] * (1 - fraction) + onset[k] * fraction;
            double o = onset[i];
            dot += o * delayed;
            left += o * o;
            right += delayed * delayed;
        }
        return dot / Math.sqrt(Math.max(0.000000001, left * right));
    }
}
