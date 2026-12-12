// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.media.AudioFormat;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.Process;
import android.os.SystemClock;
import android.view.View;

import java.io.File;
import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.nio.ShortBuffer;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * The loudness of a whole song across its length, read from its file, for the progress line drawn like a voice
 * message (SeekLine.BARS). The file is decoded once on a background thread (MediaExtractor and MediaCodec, the
 * device's own decoders) and its RMS taken in SAMPLES slices; the result is kept for the last songs played and, a byte per slice, in the cache folder. While
 * it is being read the line shows dots, then the bars grow in.
 */
public final class Waveform {
    static final int SAMPLES = 360;
    private static final int KEEP = 24;
    private static final long LIMIT_MS = 45_000;  // a file this slow to decode is left as dots

    private static final Map<String, float[]> cache = new LinkedHashMap<String, float[]>(KEEP, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, float[]> eldest) {
            return size() > KEEP;
        }
    };
    private static final Set<String> failed = new HashSet<>();
    private static String reading;
    private static File folder;  // the read waves, so a song is decoded only once
    private static WeakReference<View> waiting = new WeakReference<>(null);

    private static Field attachPath, owner, account;
    private static Method fileLoader, pathToMessage;

    private Waveform() {
    }

    /** The song's loudness (0..1 per slice), or null while it is read or when it cannot be. */
    static synchronized float[] of(Object message, View asking) {
        String path = pathOf(message);
        if (path == null) {
            return null;
        }
        float[] wave = cache.get(path);
        if (wave != null || failed.contains(path)) {
            return wave;
        }
        waiting = new WeakReference<>(asking);
        if (folder == null && asking != null) {
            folder = new File(asking.getContext().getCacheDir(), "succubus_waves");
        }
        if (reading == null) {
            reading = path;
            Thread thread = new Thread(() -> read(path), "SucWaveform");
            thread.setDaemon(true);
            thread.start();
        }
        return null;
    }

    /** True while a song's file is being read: the line keeps its dots and waits. */
    static synchronized boolean busy() {
        return reading != null;
    }

    private static void read(String path) {
        Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
        float[] wave = load(path);
        if (wave == null) {
            try {
                wave = decode(path);
            } catch (Throwable error) {
                wave = null;
            }
            if (wave != null) {
                save(path, wave);
            }
        }
        View view;
        synchronized (Waveform.class) {
            if (wave != null) {
                cache.put(path, wave);
            } else {
                if (failed.size() >= 512) {
                    failed.clear();
                }
                failed.add(path);
            }
            reading = null;
            view = waiting.get();
        }
        if (view != null) {
            view.postInvalidate();
        }
    }

    /** A file's wave on disk: named by its path, size and time, so a changed file is read again. */
    private static File stored(String path) {
        if (folder == null) {
            return null;
        }
        File file = new File(path);
        String key = path + "|" + file.length() + "|" + file.lastModified();
        return new File(folder, Integer.toHexString(key.hashCode()) + "_" + Integer.toHexString(path.length()) + ".wave");
    }

    private static float[] load(String path) {
        File file = stored(path);
        if (file == null || !file.isFile() || file.length() != SAMPLES) {
            return null;
        }
        try (java.io.FileInputStream in = new java.io.FileInputStream(file)) {
            byte[] bytes = new byte[SAMPLES];
            if (in.read(bytes) != SAMPLES) {
                return null;
            }
            float[] wave = new float[SAMPLES];
            for (int i = 0; i < SAMPLES; i++) {
                wave[i] = (bytes[i] & 0xff) / 255f;
            }
            return wave;
        } catch (Throwable error) {
            return null;
        }
    }

    private static void save(String path, float[] wave) {
        File file = stored(path);
        if (file == null) {
            return;
        }
        byte[] bytes = new byte[SAMPLES];
        for (int i = 0; i < SAMPLES; i++) {
            bytes[i] = (byte) Math.round(Math.max(0f, Math.min(1f, wave[i])) * 255f);
        }
        try {
            folder.mkdirs();
            try (java.io.FileOutputStream out = new java.io.FileOutputStream(file)) {
                out.write(bytes);
            }
        } catch (Throwable ignored) {
            // no room: the song is read again next time
        }
    }

    /** The playing file: a song from the phone's library, or a Telegram audio already downloaded. */
    private static String pathOf(Object message) {
        if (message == null) {
            return null;
        }
        try {
            if (owner == null) {
                owner = message.getClass().getField("messageOwner");
                account = message.getClass().getField("currentAccount");
            }
            Object tl = owner.get(message);
            if (tl == null) {
                return null;
            }
            if (attachPath == null) {
                attachPath = tl.getClass().getField("attachPath");
            }
            Object attached = attachPath.get(tl);
            if (attached instanceof String && !((String) attached).isEmpty() && new File((String) attached).isFile()) {
                return (String) attached;
            }
            if (fileLoader == null) {
                Class<?> loader = Class.forName("org.telegram.messenger.FileLoader", false, Waveform.class.getClassLoader());
                fileLoader = loader.getMethod("getInstance", int.class);
                for (Method method : loader.getMethods()) {
                    if (method.getName().equals("getPathToMessage") && method.getParameterTypes().length == 1) {
                        pathToMessage = method;
                    }
                }
            }
            if (pathToMessage == null) {
                return null;
            }
            Object files = fileLoader.invoke(null, account.getInt(message));
            Object file = pathToMessage.invoke(files, tl);
            return file instanceof File && ((File) file).isFile() ? ((File) file).getAbsolutePath() : null;
        } catch (Throwable error) {
            return null;
        }
    }

    private static float[] decode(String path) throws Exception {
        MediaExtractor extractor = new MediaExtractor();
        MediaCodec codec = null;
        try {
            extractor.setDataSource(path);
            MediaFormat format = null;
            for (int i = 0; i < extractor.getTrackCount(); i++) {
                MediaFormat candidate = extractor.getTrackFormat(i);
                String mime = candidate.getString(MediaFormat.KEY_MIME);
                if (mime != null && mime.startsWith("audio/")) {
                    extractor.selectTrack(i);
                    format = candidate;
                    break;
                }
            }
            if (format == null || !format.containsKey(MediaFormat.KEY_DURATION)) {
                return null;
            }
            long duration = format.getLong(MediaFormat.KEY_DURATION);
            if (duration <= 0) {
                return null;
            }
            codec = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME));
            codec.configure(format, null, null, 0);
            codec.start();
            double[] sums = new double[SAMPLES];
            int[] counts = new int[SAMPLES];
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            boolean inputDone = false;
            boolean floats = false;
            int channels = Math.max(1, format.containsKey(MediaFormat.KEY_CHANNEL_COUNT)
                    ? format.getInteger(MediaFormat.KEY_CHANNEL_COUNT) : 2);
            long started = SystemClock.uptimeMillis();
            while (true) {
                if (SystemClock.uptimeMillis() - started > LIMIT_MS) {
                    return null;
                }
                if (!inputDone) {
                    int in = codec.dequeueInputBuffer(10_000);
                    if (in >= 0) {
                        ByteBuffer buffer = codec.getInputBuffer(in);
                        int size = buffer == null ? -1 : extractor.readSampleData(buffer, 0);
                        if (size < 0) {
                            codec.queueInputBuffer(in, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputDone = true;
                        } else {
                            codec.queueInputBuffer(in, 0, size, extractor.getSampleTime(), 0);
                            extractor.advance();
                        }
                    }
                }
                int out = codec.dequeueOutputBuffer(info, 10_000);
                if (out == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat output = codec.getOutputFormat();
                    floats = output.containsKey(MediaFormat.KEY_PCM_ENCODING)
                            && output.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_FLOAT;
                    if (output.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) {
                        channels = Math.max(1, output.getInteger(MediaFormat.KEY_CHANNEL_COUNT));
                    }
                } else if (out >= 0) {
                    ByteBuffer buffer = codec.getOutputBuffer(out);
                    if (buffer != null && info.size > 0) {
                        int slot = (int) Math.min(SAMPLES - 1, Math.max(0, info.presentationTimeUs * SAMPLES / duration));
                        buffer.position(info.offset);
                        buffer.limit(info.offset + info.size);
                        ByteBuffer data = buffer.slice().order(ByteOrder.LITTLE_ENDIAN);
                        // every 4th frame of the first channel: plenty for a slice's loudness
                        double sum = 0;
                        int n = 0;
                        int stride = 4 * channels;
                        if (floats) {
                            FloatBuffer pcm = data.asFloatBuffer();
                            for (int i = 0; i < pcm.limit(); i += stride) {
                                float v = pcm.get(i);
                                sum += v * v;
                                n++;
                            }
                        } else {
                            ShortBuffer pcm = data.asShortBuffer();
                            for (int i = 0; i < pcm.limit(); i += stride) {
                                float v = pcm.get(i) / 32768f;
                                sum += v * v;
                                n++;
                            }
                        }
                        sums[slot] += sum;
                        counts[slot] += n;
                    }
                    codec.releaseOutputBuffer(out, false);
                    if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                        break;
                    }
                }
            }
            return shape(sums, counts);
        } finally {
            if (codec != null) {
                try {
                    codec.stop();
                } catch (Throwable ignored) {
                }
                codec.release();
            }
            extractor.release();
        }
    }

    /**
     * RMS per slice in decibels, laid between the song's quiet floor and its loud ceiling (the 8th and the 98th
     * percentiles, so a click or a silent intro does not flatten the rest), as a voice message's bars are.
     */
    private static float[] shape(double[] sums, int[] counts) {
        float[] db = new float[SAMPLES];
        for (int i = 0; i < SAMPLES; i++) {
            double rms = counts[i] > 0 ? Math.sqrt(sums[i] / counts[i]) : 0;
            db[i] = (float) (20 * Math.log10(Math.max(rms, 1e-5)));
        }
        for (int i = 0; i < SAMPLES; i++) {  // a slice the decoder skipped takes its neighbour's
            if (counts[i] == 0 && i > 0) {
                db[i] = db[i - 1];
            }
        }
        float[] sorted = db.clone();
        Arrays.sort(sorted);
        float floor = sorted[(int) (SAMPLES * 0.08f)];
        float ceiling = sorted[(int) (SAMPLES * 0.98f)];
        float range = Math.max(6f, ceiling - floor);
        float[] wave = new float[SAMPLES];
        for (int i = 0; i < SAMPLES; i++) {
            wave[i] = Math.max(0f, Math.min(1f, (db[i] - floor) / range));
        }
        return wave;
    }
}
