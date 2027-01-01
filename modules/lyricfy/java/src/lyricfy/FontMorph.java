package lyricfy;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PathMeasure;
import android.graphics.Typeface;
import android.os.Build;
import android.text.TextPaint;
import java.io.File;
import java.io.RandomAccessFile;
import java.util.Arrays;

/** Precomputed weight ramps and sampled glyph outlines. Confined to the UI thread. */
final class FontMorph {
    static final int WEIGHT_STEPS = 25;
    static final int MAX_CONTOURS = 6;
    static final int SAMPLES_PER_CONTOUR = 24;
    private static final Paint MEASURE_PAINT = new Paint();
    private static final int CAPACITY = 384;
    private static final int STRIDE = SAMPLES_PER_CONTOUR * 2;
    private static final String NO_LIGATURES = "'liga' 0, 'clig' 0, 'dlig' 0";
    private final Typeface[][] mainRamps = new Typeface[LyricsMath.SCRIPT_COUNT][WEIGHT_STEPS];
    private final Typeface[][] bgRamps = new Typeface[LyricsMath.SCRIPT_COUNT][WEIGHT_STEPS];
    private final boolean[] mainDiscreteBridge = new boolean[LyricsMath.SCRIPT_COUNT];
    private final boolean[] bgDiscreteBridge = new boolean[LyricsMath.SCRIPT_COUNT];
    private static boolean systemFontProbed;
    private static String systemFontPath;
    private static float[] systemFontAxis;
    private static final int RAMP_CACHE_MAX = 16;
    private static final java.util.LinkedHashMap<String, CachedRamp> RAMP_CACHE =
            new java.util.LinkedHashMap<String, CachedRamp>(16, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(java.util.Map.Entry<String, CachedRamp> eldest) {
                    return size() > RAMP_CACHE_MAX;
                }
            };
    private static final class CachedRamp {
        final Typeface[] ramp;
        final boolean discreteBridge;
        CachedRamp(Typeface[] ramp, boolean discreteBridge) {
            this.ramp = ramp;
            this.discreteBridge = discreteBridge;
        }
    }
    private final Typeface[] active = new Typeface[LyricsMath.SCRIPT_COUNT];
    private final Typeface[] inactive = new Typeface[LyricsMath.SCRIPT_COUNT];
    private final String[] paths = new String[LyricsMath.SCRIPT_COUNT];
    private final String[] pathStamps = new String[LyricsMath.SCRIPT_COUNT];
    private final MorphGlyph[] cache = new MorphGlyph[CAPACITY];
    private final Path tmpPathA = new Path(), tmpPathB = new Path(), drawPath = new Path();
    private final PathMeasure tmpPm = new PathMeasure();
    private final float[] tmpPos = new float[2], tmpScratch = new float[STRIDE];
    private final float[] lerpBuf = new float[MAX_CONTOURS * STRIDE];
    private Typeface base;
    private int mainMin, mainMax, bgMin, bgMax;
    private boolean vector, configured;
    private long clock;

    static final class MorphGlyph {
        final int contourCount;
        final float[] ptsA, ptsB;
        final float advA, advB, cellAdv;
        private final char[] chars;
        private final int hash, size;
        private final Typeface activeFace, inactiveFace;
        private long used;
        MorphGlyph(int n, float[] a, float[] b, float aa, float ab, char[] c, int h, int sz,
                   Typeface af, Typeface inf) {
            contourCount = n; ptsA = a; ptsB = b; advA = aa; advB = ab;
            cellAdv = Math.max(aa, ab); chars = c; hash = h; size = sz;
            activeFace = af; inactiveFace = inf;
        }
    }

    void configure(Typeface baseFace, Typeface[] activeCustom, Typeface[] inactiveCustom,
                   String[] activePaths, int mainMinW, int mainMaxW, int bgMinW, int bgMaxW,
                   boolean vectorMorphEnabled) {
        int mn = LyricsMath.clampWeight(mainMinW), mx = LyricsMath.clampWeight(mainMaxW);
        int bn = LyricsMath.clampWeight(bgMinW), bx = LyricsMath.clampWeight(bgMaxW);
        boolean changed = !configured || base != baseFace || mainMin != mn || mainMax != mx
                || bgMin != bn || bgMax != bx || vector != vectorMorphEnabled;
        for (int i = 0; i < active.length; i++) {
            Typeface a = item(activeCustom, i), in = item(inactiveCustom, i);
            String path = a != null ? pathItem(activePaths, i)
                    : (item(activeCustom, 0) != null ? pathItem(activePaths, 0) : null);
            String stamp = fileStamp(path);
            if (active[i] != a || inactive[i] != in || !equal(paths[i], path) || !equal(pathStamps[i], stamp)) {
                changed = true;
            }
        }
        if (!changed) return;
        base = baseFace; mainMin = mn; mainMax = mx; bgMin = bn; bgMax = bx;
        vector = vectorMorphEnabled; configured = true;
        for (int i = 0; i < active.length; i++) {
            active[i] = item(activeCustom, i); inactive[i] = item(inactiveCustom, i);
            paths[i] = active[i] != null ? pathItem(activePaths, i)
                    : (item(activeCustom, 0) != null ? pathItem(activePaths, 0) : null);
            pathStamps[i] = fileStamp(paths[i]);
            Typeface face = resolveActive(i, base);
            boolean customSlot = active[i] != null || active[0] != null;
            float[] axis = paths[i] == null ? null : weightAxis(paths[i]);
            mainDiscreteBridge[i] = fillRamp(mainRamps[i], face, customSlot, paths[i], axis, i, mn, mx);
            bgDiscreteBridge[i] = fillRamp(bgRamps[i], face, customSlot, paths[i], axis, i, bn, bx);
        }
        clearCache();
    }

    private static boolean equal(String a, String b) { return a == b || (a != null && a.equals(b)); }
    private static String fileStamp(String path) {
        if (path == null || path.isEmpty()) return "";
        try {
            File f = new File(path);
            return f.lastModified() + ":" + f.length();
        } catch (RuntimeException ignored) {
            return "";
        }
    }
    private static Typeface item(Typeface[] a, int i) { return a != null && i < a.length ? a[i] : null; }
    private static String pathItem(String[] a, int i) { return a != null && i < a.length ? a[i] : null; }
    private static int slot(int s) { return s >= 0 && s < LyricsMath.SCRIPT_COUNT ? s : 0; }
    private Typeface resolveActive(int s, Typeface fallback) {
        Typeface f = active[slot(s)]; return f != null ? f : active[0] != null ? active[0] : fallback;
    }
    Typeface resolveActiveFace(int s, Typeface fallback) {
        return resolveActive(s, fallback);
    }
    Typeface resolveInactiveFace(int s, Typeface fallback) {
        final int idx = slot(s);
        final Typeface f = inactive[idx];
        if (f != null) return f;
        // Keep a script-specific active font intact if no script-specific inactive font was configured.
        if (idx != LyricsMath.SCRIPT_DEFAULT && active[idx] != null) return active[idx];
        return inactive[0] != null ? inactive[0] : fallback;
    }
    boolean isVectorEnabled() {
        return vector;
    }
    boolean hasVectorMorph(int s, Typeface baseFace) {
        Typeface a = resolveActive(s, baseFace), b = resolveInactiveFace(s, baseFace);
        return vector && b != null && b != a;
    }
    boolean isVectorOrWeightBridgeActive(boolean backing) {
        if (vector) return true;
        for (boolean bridge : backing ? bgDiscreteBridge : mainDiscreteBridge) if (bridge) return true;
        return false;
    }
    boolean hasVectorMorph(int s, boolean backing, Typeface baseFace) {
        return (vector && hasVectorMorph(s, baseFace))
                || (backing ? bgDiscreteBridge : mainDiscreteBridge)[slot(s)];
    }
    Typeface resolveMorphInactiveFace(int s, boolean backing, Typeface baseFace) {
        if (vector && hasVectorMorph(s, baseFace)) {
            return resolveInactiveFace(s, baseFace);
        }
        if ((backing ? bgDiscreteBridge : mainDiscreteBridge)[slot(s)]) {
            return (backing ? bgRamps : mainRamps)[slot(s)][0];
        }
        return resolveInactiveFace(s, baseFace);
    }
    Typeface resolveMorphActiveFace(int s, boolean backing, Typeface baseFace) {
        if (vector && hasVectorMorph(s, baseFace)) {
            return hasCustomWeight(backing) ? resolveActiveWeightFace(s, backing, baseFace) : resolveActive(s, baseFace);
        }
        if ((backing ? bgDiscreteBridge : mainDiscreteBridge)[slot(s)]) {
            return (backing ? bgRamps : mainRamps)[slot(s)][WEIGHT_STEPS - 1];
        }
        return resolveActive(s, baseFace);
    }
    boolean hasCustomWeight(boolean backing) {
        int a = backing ? bgMin : mainMin, b = backing ? bgMax : mainMax;
        return a > 0 && b > 0;
    }
    boolean hasWeightMorph(boolean backing) {
        return hasCustomWeight(backing) && (backing ? bgMin != bgMax : mainMin != mainMax);
    }
    Typeface resolveActiveWeightFace(int s, boolean backing, Typeface fallback) {
        return resolveWeightFace(s, backing, 1f, fallback);
    }
    Typeface resolveWeightFace(int s, boolean backing, float holdFactor, Typeface fallback) {
        if (!hasCustomWeight(backing)) return resolveActive(s, fallback);
        Typeface f = (backing ? bgRamps : mainRamps)[slot(s)][LyricsMath.weightStepIndex(holdFactor, WEIGHT_STEPS)];
        return f != null ? f : resolveActive(s, fallback);
    }
    private static boolean fillRamp(Typeface[] ramp, Typeface face, boolean customSlot, String customPath,
                                    float[] axis, int scriptSlot, int min, int max) {
        if (min <= 0 || max <= 0) {
            Arrays.fill(ramp, face);
            return false;
        }
        final boolean isCustom = customSlot || customPath != null;
        String path = customPath;
        if (!isCustom && scriptSlot != LyricsMath.SCRIPT_CJK && Build.VERSION.SDK_INT >= 26) {
            findSystemVariableFont();
            path = systemFontPath;
            axis = systemFontAxis;
        }
        final String stamp = path != null ? fileStamp(path) : "";
        final String key = (path != null
                ? (path + "@" + stamp + (isCustom ? "|custom@" + System.identityHashCode(face) : "|sys"))
                : ("face@" + System.identityHashCode(face)))
                + "|" + min + "|" + max + "|" + scriptSlot;
        synchronized (RAMP_CACHE) {
            final CachedRamp hit = RAMP_CACHE.get(key);
            if (hit != null) {
                System.arraycopy(hit.ramp, 0, ramp, 0, WEIGHT_STEPS);
                return hit.discreteBridge;
            }
        }
        boolean vfUsed = path != null && axis != null && Build.VERSION.SDK_INT >= 26;
        boolean vfBuilt = vfUsed;
        for (int k = 0; k < WEIGHT_STEPS; k++) {
            if (k > 0 && min == max) { ramp[k] = ramp[0]; continue; }
            Typeface f = face;
            int w = LyricsMath.interpolatedWeight(min, max, k / (float) (WEIGHT_STEPS - 1));
            try {
                if (vfUsed) {
                    float v = Math.max(axis[0], Math.min(axis[1], w));
                    f = new Typeface.Builder(new File(path))
                            .setFontVariationSettings("'wght' " + Math.round(v))
                            .setWeight(w)
                            .setFallback("sans-serif")
                            .build();
                    if (f == null) {
                        vfBuilt = false;
                        f = fallbackWeightFace(isCustom, face, w);
                    }
                } else {
                    f = fallbackWeightFace(isCustom, face, w);
                }
            } catch (RuntimeException ignored) {
                vfBuilt = false;
                f = fallbackWeightFace(isCustom, face, w);
            }
            ramp[k] = f;
        }
        if (min == max) {
            synchronized (RAMP_CACHE) {
                RAMP_CACHE.put(key, new CachedRamp(ramp.clone(), false));
            }
            return false;
        }
        boolean bridge = false;
        if (!isCustom) {
            if (scriptSlot != LyricsMath.SCRIPT_CJK) {
                int distinctWidths = countDistinctWidths(ramp);
                if (vfUsed && (!vfBuilt || distinctWidths < 6) && Build.VERSION.SDK_INT >= 28) {
                    for (int k = 0; k < WEIGHT_STEPS; k++) {
                        int w = LyricsMath.interpolatedWeight(min, max, k / (float) (WEIGHT_STEPS - 1));
                        ramp[k] = Typeface.create(Typeface.SANS_SERIF, w, false);
                    }
                    vfBuilt = false;
                    distinctWidths = countDistinctWidths(ramp);
                }
                bridge = !vfBuilt && distinctWidths < 10 && ramp[0] != null
                        && ramp[WEIGHT_STEPS - 1] != null && !ramp[0].equals(ramp[WEIGHT_STEPS - 1]);
            }
        } else if (!vfBuilt) {
            // Keep static custom fonts (never replace with SANS_SERIF); crossfade if Regular/Bold differ.
            bridge = ramp[0] != null && ramp[WEIGHT_STEPS - 1] != null
                    && !ramp[0].equals(ramp[WEIGHT_STEPS - 1]);
        }
        synchronized (RAMP_CACHE) {
            RAMP_CACHE.put(key, new CachedRamp(ramp.clone(), bridge));
        }
        return bridge;
    }

    private static Typeface fallbackWeightFace(boolean isCustom, Typeface face, int w) {
        if (isCustom) {
            if (face != null && Build.VERSION.SDK_INT >= 28) {
                return Typeface.create(face, w, false);
            }
            return face;
        }
        return Build.VERSION.SDK_INT >= 28 ? Typeface.create(Typeface.SANS_SERIF, w, false) : Typeface.SANS_SERIF;
    }

    private static int countDistinctWidths(Typeface[] ramp) {
        MEASURE_PAINT.setTextSize(64f);
        int distinct = 0;
        float prev = 0f;
        for (int k = 0; k < WEIGHT_STEPS; k++) {
            MEASURE_PAINT.setTypeface(ramp[k]);
            float width = MEASURE_PAINT.measureText("HMWmg0");
            if (k == 0 || Math.abs(width - prev) > 0.05f) distinct++;
            prev = width;
        }
        return distinct;
    }
    private static synchronized void findSystemVariableFont() {
        if (systemFontProbed) return;
        systemFontProbed = true;
        String[] known = {"Roboto-Regular.ttf", "RobotoFlex-Regular.ttf", "MiSansVF.ttf",
                "SamsungOne-Regular.ttf", "OnePlusSans3-VF.ttf", "NotoSans-VF.ttf"};
        for (String name : known) if (acceptSystemFont("/system/fonts/" + name)) return;
        if (Build.VERSION.SDK_INT >= 29) {
            try {
                String candidate = null;
                for (android.graphics.fonts.Font font : android.graphics.fonts.SystemFonts.getAvailableFonts()) {
                    File file = font.getFile();
                    if (file == null) continue;
                    String name = file.getName().toLowerCase(java.util.Locale.ROOT);
                    if (!name.endsWith(".ttf") || name.contains("italic") || name.contains("condensed")
                            || name.contains("mono") || (name.contains("serif") && !name.contains("sans"))) continue;
                    boolean preferred = name.contains("roboto") || name.contains("sans") || name.contains("flex")
                            || name.contains("misans") || name.contains("samsungone");
                    if (preferred && acceptSystemFont(file.getPath())) return;
                    if (!preferred && candidate == null) {
                        float[] a = weightAxis(file.getPath());
                        if (a != null && a[1] - a[0] >= 200f) candidate = file.getPath();
                    }
                }
                if (candidate != null) acceptSystemFont(candidate);
            } catch (RuntimeException | LinkageError ignored) { }
        }
    }
    private static boolean acceptSystemFont(String path) {
        float[] axis = weightAxis(path);
        if (axis == null || axis[1] - axis[0] < 200f) return false;
        systemFontPath = path; systemFontAxis = axis; return true;
    }
    private static float[] weightAxis(String path) {
        try (RandomAccessFile f = new RandomAccessFile(path, "r")) {
            return LyricsMath.parseWeightAxis(f);
        } catch (Exception ignored) { }
        return null;
    }
    void clearCache() { Arrays.fill(cache, null); clock = 0; }
    private static int hash(char[] c, int start, int count) {
        int h = 1; for (int i = 0; i < count; i++) h = 31 * h + c[start + i]; return h;
    }
    private MorphGlyph find(char[] chars, int start, int count, int size, Typeface a, Typeface b) {
        int h = hash(chars, start, count);
        for (MorphGlyph g : cache) {
            if (g == null || g.hash != h || g.size != size || g.chars.length != count
                    || g.activeFace != a || g.inactiveFace != b) continue;
            int i = 0; while (i < count && g.chars[i] == chars[start + i]) i++;
            if (i == count) { g.used = ++clock; return g; }
        }
        return null;
    }
    /** Call during layout; never from onDraw. Restores the supplied paint. */
    MorphGlyph prepareGlyph(char[] chars, int start, int count, int scriptSlot, TextPaint paint, Typeface baseFace) {
        return prepareGlyph(chars, start, count, scriptSlot, false, paint, baseFace);
    }
    MorphGlyph prepareGlyph(char[] chars, int start, int count, int scriptSlot, boolean backing, TextPaint paint, Typeface baseFace) {
        if (!hasVectorMorph(scriptSlot, backing, baseFace) || count <= 0) return null;
        Typeface a = resolveMorphActiveFace(scriptSlot, backing, baseFace), b = resolveMorphInactiveFace(scriptSlot, backing, baseFace);
        int size = Math.round(paint.getTextSize() * 4f);
        MorphGlyph found = find(chars, start, count, size, a, b);
        if (found != null) return found;
        Typeface old = paint.getTypeface(); String features = paint.getFontFeatureSettings();
        final boolean sampleOutlines = LyricsMath.allowOutlineMorph(scriptSlot);
        float aa, ab; int na = 0, nb = 0;
        float[] pa = sampleOutlines ? new float[MAX_CONTOURS * STRIDE] : null;
        float[] pb = sampleOutlines ? new float[MAX_CONTOURS * STRIDE] : null;
        try {
            // Keep shaping for complex scripts; callers should supply complete clusters.
            if (scriptSlot != LyricsMath.SCRIPT_ARABIC) paint.setFontFeatureSettings(NO_LIGATURES);
            paint.setTypeface(b); aa = paint.measureText(chars, start, count);
            if (sampleOutlines) {
                tmpPathA.rewind(); paint.getTextPath(chars, start, count, 0f, 0f, tmpPathA);
                na = sample(tmpPathA, pa);
            }
            paint.setTypeface(a); ab = paint.measureText(chars, start, count);
            if (sampleOutlines) {
                tmpPathB.rewind(); paint.getTextPath(chars, start, count, 0f, 0f, tmpPathB);
                nb = sample(tmpPathB, pb);
            }
        } finally { paint.setTypeface(old); paint.setFontFeatureSettings(features); }
        int n = sampleOutlines && na > 0 && nb > 0 ? Math.max(na, nb) : 0;
        if (n > 0) {
            sort(pa, na); sort(pb, nb);
            collapseExtras(pa, na, n); collapseExtras(pb, nb, n);
            float cell = Math.max(aa, ab), sa = (cell - aa) * .5f, sb = (cell - ab) * .5f;
            for (int i = 0; i < n * STRIDE; i += 2) { pa[i] += sa; pb[i] += sb; }
        }
        char[] copy = Arrays.copyOfRange(chars, start, start + count);
        MorphGlyph g = new MorphGlyph(n, n > 0 ? Arrays.copyOf(pa, n * STRIDE) : null,
                n > 0 ? Arrays.copyOf(pb, n * STRIDE) : null,
                aa, ab, copy, hash(chars, start, count), size, a, b);
        int victim = 0;
        for (int i = 0; i < CAPACITY; i++) {
            if (cache[i] == null) { victim = i; break; }
            if (cache[i].used < cache[victim].used) victim = i;
        }
        g.used = ++clock; cache[victim] = g; return g;
    }
    private int sample(Path path, float[] out) {
        tmpPm.setPath(path, false); int n = 0;
        do {
            float length = tmpPm.getLength();
            if (length <= 0f) return 0;
            if (n == MAX_CONTOURS) return 0;
            for (int i = 0; i < SAMPLES_PER_CONTOUR; i++) {
                if (!tmpPm.getPosTan(length * i / SAMPLES_PER_CONTOUR, tmpPos, null)) return 0;
                out[n * STRIDE + i * 2] = tmpPos[0]; out[n * STRIDE + i * 2 + 1] = tmpPos[1];
            }
            LyricsMath.normalizeContourOrder(out, n * STRIDE, SAMPLES_PER_CONTOUR, tmpScratch);
            n++;
        } while (tmpPm.nextContour());
        return n;
    }
    private void sort(float[] points, int n) {
        for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) {
            if (Math.abs(LyricsMath.signedContourArea(points, j * STRIDE, SAMPLES_PER_CONTOUR))
                    > Math.abs(LyricsMath.signedContourArea(points, i * STRIDE, SAMPLES_PER_CONTOUR))) {
                System.arraycopy(points, i * STRIDE, tmpScratch, 0, STRIDE);
                System.arraycopy(points, j * STRIDE, points, i * STRIDE, STRIDE);
                System.arraycopy(tmpScratch, 0, points, j * STRIDE, STRIDE);
            }
        }
    }
    private static void collapseExtras(float[] p, int count, int target) {
        float x = 0f, y = 0f;
        for (int i = 0; i < STRIDE; i += 2) { x += p[i]; y += p[i + 1]; }
        x /= SAMPLES_PER_CONTOUR; y /= SAMPLES_PER_CONTOUR;
        for (int i = count * STRIDE; i < target * STRIDE; i += 2) { p[i] = x; p[i + 1] = y; }
    }
    boolean drawMorphedGlyph(Canvas canvas, char[] chars, int start, int count, int scriptSlot,
                             float gx, float baselineY, float morphT, TextPaint paint, Typeface baseFace) {
        return drawMorphedGlyph(canvas, chars, start, count, scriptSlot, false, gx, baselineY, morphT, paint, baseFace);
    }
    boolean drawMorphedGlyph(Canvas canvas, char[] chars, int start, int count, int scriptSlot, boolean backing,
                             float gx, float baselineY, float morphT, TextPaint paint, Typeface baseFace) {
        if (!LyricsMath.allowOutlineMorph(scriptSlot) || !hasVectorMorph(scriptSlot, backing, baseFace)) return false;
        MorphGlyph g = find(chars, start, count, Math.round(paint.getTextSize() * 4f),
                resolveMorphActiveFace(scriptSlot, backing, baseFace), resolveMorphInactiveFace(scriptSlot, backing, baseFace));
        if (g == null || g.contourCount == 0) return false;
        LyricsMath.lerpContour(g.ptsA, g.ptsB, lerpBuf, g.contourCount * STRIDE, morphT);
        drawPath.rewind();
        for (int c = 0; c < g.contourCount; c++) {
            int off = c * STRIDE; drawPath.moveTo(gx + lerpBuf[off], baselineY + lerpBuf[off + 1]);
            for (int i = 2; i < STRIDE; i += 2) drawPath.lineTo(gx + lerpBuf[off + i], baselineY + lerpBuf[off + i + 1]);
            drawPath.close();
        }
        drawPath.setFillType(Path.FillType.EVEN_ODD);
        canvas.drawPath(drawPath, paint); return true;
    }
}
