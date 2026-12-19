// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RecordingCanvas;
import android.graphics.RectF;
import android.graphics.RenderEffect;
import android.graphics.RenderNode;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.widget.AbsListView;
import android.widget.FrameLayout;
import android.widget.ScrollView;

import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import java.util.WeakHashMap;

/**
 * Live glass: a surface that blurs, tints and bends what is really drawn under it in the player, frame by frame.
 *
 * How: the glass is a view of its own, placed in the parent's drawing order right above what it covers. When it
 * draws, it records a RenderNode that replays the parent's base (its background and the blurred cover from
 * Backdrop) and the sibling views below it, each through ViewGroup.drawChild, which reuses the display list the
 * sibling has just recorded: no view draws twice, and a list that scrolls under the glass moves in it. The node
 * gets a RenderEffect chain on the GPU: Gaussian blur, a color matrix (saturation, brightness) and, for liquid and
 * ColorOS glass, an AGSL lens that bends the picture toward the rim. Tint, grain, light and rim are painted over.
 * The same idea as Dimezis' BlurView (Apache-2.0) on Android 12+, written here from scratch.
 *
 * Materials ("sets") are the kinds of Backdrop: 2 Gaussian, 3 vivid, 4 frosted, 5 liquid, 6 ColorOS. Any number
 * of glass surfaces can live in a parent, each by its key. Before Android 12, or off the hardware canvas, a surface
 * falls back to Backdrop's picture of the cover. Static calls only: Python cannot hold objects of this DEX.
 */
public final class Glass {

    /** A material: blur dp, saturation, brightness, tint over a dark / a light theme, milky (white tint on light),
     * grain, bend dp, lens edge dp, light field, contour glow, rim (1: the tilting highlight), shadow. */
    private static final class Material {
        final float blur, saturation, brightness, tintDark, tintLight, grain, bend, edge, field, glow, rim, shadow;
        final boolean milky;

        Material(float blur, float saturation, float brightness, float tintDark, float tintLight, boolean milky,
                 float grain, float bend, float edge, float field, float glow, float rim, float shadow) {
            this.blur = blur;
            this.saturation = saturation;
            this.brightness = brightness;
            this.tintDark = tintDark;
            this.tintLight = tintLight;
            this.milky = milky;
            this.grain = grain;
            this.bend = bend;
            this.edge = edge;
            this.field = field;
            this.glow = glow;
            this.rim = rim;
            this.shadow = shadow;
        }
    }

    private static final Map<Integer, Material> MATERIALS = new HashMap<>();

    static {
        // Gaussian: blur only, a light veil
        MATERIALS.put(Backdrop.GAUSS, new Material(18f, 1.1f, 1f, 0.18f, 0.22f, false, 0f, 0f, 0f, 0f, 0f, 0f, 0f));
        // vivid, Mornye's backdrop as a surface: saturated and a little darker
        MATERIALS.put(Backdrop.VIVID, new Material(24f, 1.7f, 0.85f, 0.16f, 0.20f, false, 0f, 0f, 0f, 0f, 0f, 0f, 0f));
        // frosted: blurred hard, greyed a little, the surface's color over it, fine grain, a hairline on top
        MATERIALS.put(Backdrop.FROST, new Material(26f, 0.85f, 1f, 0.52f, 0.58f, false, 0.06f, 0f, 0f, 0f, 0f, 0.14f, 0f));
        // liquid (Apple, WWDC 2025): little blur, a lens at the rim, a highlight that turns with the phone's tilt
        MATERIALS.put(Backdrop.LIQUID, new Material(4f, 1.3f, 1f, 0.12f, 0.16f, false, 0f, 16f, 20f, 0f, 0f, 1f, 0.8f));
        // ColorOS 16 Luminous / Light Field design: heavy frosted blur, saturated, milky on light, a soft field of
        // light across it and a contour glow round it (ColorOS 17); refraction only a hint
        MATERIALS.put(Backdrop.COLOROS, new Material(30f, 1.35f, 1.05f, 0.30f, 0.40f, true, 0.02f, 4f, 10f, 0.16f, 0.35f, 0.6f, 1f));
    }

    public static String why = "";

    private static final HashMap<String, WeakReference<Surface>> SURFACES = new HashMap<>();
    /** A list's room at its end: its own padding, under the tab bar, under the floating card. Kept apart, so that one
     *  does not wipe out another. */
    private static final WeakHashMap<View, int[]> ROOM = new WeakHashMap<>();
    private static final int OWN = 0, BAR = 1, CARD = 2;
    private static final WeakHashMap<View, Boolean> HOLDERS = new WeakHashMap<>();
    private static Method drawChild;
    private static boolean drawChildBroken;

    // the parent's background color under everything (Backdrop replays the blurred cover over it)
    private static int baseColor = Color.BLACK;

    // the light, from the phone's tilt: a direction in the glass's plane, top left at rest
    private static float lightX = -0.54f;
    private static float lightY = -0.84f;
    private static SensorManager sensors;
    private static SensorEventListener tilt;
    private static long tiltAt;

    private Glass() {
    }

    // -- the calls from Python

    /**
     * A glass surface named key in parent, at the given index of its children: what is below it is what it shows.
     * Returns its holder, a plain FrameLayout as large as the parent with the glass inside: Python may hold and
     * sort that one (a class of this DEX it may not, see the class comment). Null when it failed.
     */
    public static ViewGroup attach(ViewGroup parent, String key, int index) {
        try {
            Surface old = get(key);
            if (old != null) {
                if (old.host() == parent) {
                    return old.holder();
                }
                remove(key);
            }
            dropStale(parent);
            FrameLayout holder = new FrameLayout(parent.getContext());
            holder.setClipChildren(false);
            holder.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            Surface surface = new Surface(parent.getContext());
            holder.addView(surface);
            parent.addView(holder, Math.max(0, Math.min(index, parent.getChildCount())));
            HOLDERS.put(holder, Boolean.TRUE);
            SURFACES.put(key, new WeakReference<>(surface));
            return holder;
        } catch (Throwable t) {
            why = "attach: " + t;
            return null;
        }
    }

    /**
     * The glass of the plugin's previous build, left in parent when the plugin was updated without restarting the
     * app: its holder holds a Surface of the same name from another class loader. This build never knew it (its own
     * SURFACES start empty), so it stayed there under the new glass, and Python stumbled on it when it walked the
     * views for a touch.
     */
    private static void dropStale(ViewGroup parent) {
        for (int i = parent.getChildCount() - 1; i >= 0; i--) {
            View child = parent.getChildAt(i);
            if (!(child instanceof FrameLayout) || ((FrameLayout) child).getChildCount() != 1) {
                continue;
            }
            Class<?> inner = ((FrameLayout) child).getChildAt(0).getClass();
            if (inner != Surface.class && inner.getName().equals(Surface.class.getName())) {
                parent.removeViewAt(i);
            }
        }
    }

    static boolean isHolder(View view) {
        return HOLDERS.containsKey(view);
    }

    /** The parent's background color, painted first under the replayed views. */
    public static void base(int color) {
        baseColor = color;
    }

    /**
     * Where the glass is and what it is made of. left..bottom: the glass itself in the parent's pixels; radius: its
     * corners; kind: the material; surface, text: the player's background and text colors; strength: 0..1 of the
     * blur; alpha: 0..1, how far it shows. The view itself is laid out a shadow's width larger than the glass.
     */
    public static void place(String key, int left, int top, int right, int bottom, float radius, int kind, int surface,
                             int text, boolean dark, float strength, float alpha) {
        Surface view = get(key);
        if (view == null) {
            return;
        }
        Material material = MATERIALS.get(kind);
        if (material == null || right <= left || bottom <= top || alpha <= 0.01f) {
            if (view.getVisibility() != View.GONE) {
                view.setVisibility(View.GONE);
                refreshTilt(view.getContext());
            }
            return;
        }
        float density = view.getResources().getDisplayMetrics().density;
        int pad = material.shadow > 0f || material.glow > 0f ? Math.round(18f * density) : 0;
        boolean changed = view.set(material, kind, right - left, bottom - top, radius, surface, text, dark, strength, alpha, pad);
        if (view.getVisibility() != View.VISIBLE) {
            view.setVisibility(View.VISIBLE);
            refreshTilt(view.getContext());
        }
        ViewGroup holder = view.holder();
        int dx = holder == null ? 0 : holder.getLeft();
        int dy = holder == null ? 0 : holder.getTop();
        int l = left - pad - dx;
        int t = top - pad - dy;
        int r = right + pad - dx;
        int b = bottom + pad - dy;
        if (view.getLeft() != l || view.getTop() != t || view.getRight() != r || view.getBottom() != b) {
            // in the holder's own terms too, or its next layout would put the glass back in its corner
            FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(r - l, b - t);
            params.leftMargin = l;
            params.topMargin = t;
            view.setLayoutParams(params);
            view.measure(View.MeasureSpec.makeMeasureSpec(r - l, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(b - t, View.MeasureSpec.EXACTLY));
            view.layout(l, t, r, b);
            changed = true;
        }
        if (changed) {
            view.invalidate();
        }
    }

    public static void hide(String key) {
        Surface view = get(key);
        if (view != null && view.getVisibility() != View.GONE) {
            view.setVisibility(View.GONE);
            refreshTilt(view.getContext());
        }
    }

    /** What is under the glass changed in a way its recording cannot follow: a view shown or hidden, a new cover. */
    public static void refresh() {
        for (Surface view : all()) {
            view.invalidate();
        }
    }

    /**
     * Puts the glass named key on top of its parent, and the given views over it in their order (the tab bar's own
     * views): everything else, the tabs' screens added later included, is then under the glass. Moves nothing when
     * the order is right already, so it is cheap on every layout.
     */
    public static void front(String key, View[] over) {
        Surface surface = get(key);
        ViewGroup parent = surface == null ? null : surface.host();
        if (parent == null) {
            return;
        }
        View glass = surface.holder();
        int count = parent.getChildCount();
        int tail = 1 + (over == null ? 0 : over.length);
        boolean right = count >= tail && parent.getChildAt(count - tail) == glass;
        for (int i = 0; right && over != null && i < over.length; i++) {
            right = parent.getChildAt(count - tail + 1 + i) == over[i];
        }
        if (right) {
            return;
        }
        glass.bringToFront();
        if (over != null) {
            for (View view : over) {
                if (view != null && view.getParent() == parent) {
                    view.bringToFront();
                }
            }
        }
        parent.invalidate();
    }

    /** Puts view just below the glass named key, so the glass shows it (a tab's screen under the tab bar). */
    public static void lower(String key, View view) {
        Surface surface = get(key);
        ViewGroup parent = surface == null ? null : surface.host();
        if (parent == null || view == null || view.getParent() != parent) {
            return;
        }
        View glass = surface.holder();
        if (parent.indexOfChild(view) < parent.indexOfChild(glass)) {
            return;
        }
        parent.removeView(view);
        parent.addView(view, parent.indexOfChild(glass));
    }

    /**
     * Lets the lists in root scroll under a glass of the given height at the bottom: each list or scroll view gets
     * that much room at its end and draws into it; 0 takes it back. Cheap to call on every layout.
     */
    public static void underlay(View root, int bottom) {
        if (root == null) {
            return;
        }
        if (root instanceof AbsListView || root instanceof ScrollView || isScroller(root)) {
            room((ViewGroup) root, BAR, bottom);
            return;
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                underlay(group.getChildAt(i), bottom);
            }
        }
    }

    /** Room at the end of a list for the card that floats over the page (the mini player). */
    public static void card(View list, int bottom) {
        if (list instanceof ViewGroup) {
            room((ViewGroup) list, CARD, bottom);
        }
    }

    private static void room(ViewGroup list, int part, int size) {
        int[] parts = ROOM.get(list);
        if (parts == null) {
            if (size == 0) {
                return;
            }
            parts = new int[]{list.getPaddingBottom(), 0, 0};
            ROOM.put(list, parts);
        }
        if (parts[part] == size) {
            return;
        }
        parts[part] = size;
        list.setClipToPadding(false);
        list.setPadding(list.getPaddingLeft(), list.getPaddingTop(), list.getPaddingRight(), parts[OWN] + parts[BAR] + parts[CARD]);
    }

    private static boolean isScroller(View view) {
        String name = view.getClass().getName();
        return view instanceof ViewGroup && (name.endsWith("RecyclerView") || name.endsWith("NestedScrollView"));
    }

    public static void remove(String key) {
        WeakReference<Surface> ref = SURFACES.remove(key);
        Surface view = ref == null ? null : ref.get();
        if (view != null && view.host() != null) {
            view.host().removeView(view.holder());
        }
    }

    public static void release() {
        for (String key : new ArrayList<>(SURFACES.keySet())) {
            remove(key);
        }
        stopTilt();
    }

    /** "live", "fallback" or the last error: what the glass is doing, for the log. */
    public static String whyGlass() {
        return why;
    }

    /** One line about a surface for the log: its place among its parent's children, its box, what covers it. */
    public static String state(String key) {
        Surface view = get(key);
        if (view == null) {
            return key + ": none, " + why;
        }
        StringBuilder out = new StringBuilder(key).append(": ");
        if (view.host() != null) {
            ViewGroup parent = view.host();
            int me = parent.indexOfChild(view.holder());
            out.append("index ").append(me).append('/').append(parent.getChildCount());
            int over = 0;
            for (int i = me + 1; i < parent.getChildCount(); i++) {
                View child = parent.getChildAt(i);
                if (child.getVisibility() == View.VISIBLE && child.getBottom() > view.getTop() + view.getHeight() / 2
                        && child.getTop() < view.getTop() + view.getHeight() / 2 && child.getWidth() > view.getWidth() / 2) {
                    over++;
                    out.append(" over:").append(child.getClass().getSimpleName());
                }
            }
        } else {
            out.append("no parent");
        }
        out.append(" box ").append(view.getLeft()).append(',').append(view.getTop()).append('-').append(view.getRight())
                .append(',').append(view.getBottom()).append(" vis ").append(view.getVisibility())
                .append(" drawn ").append(view.drawn).append(", ").append(why);
        return out.toString();
    }

    private static Surface get(String key) {
        WeakReference<Surface> ref = SURFACES.get(key);
        return ref == null ? null : ref.get();
    }

    private static ArrayList<Surface> all() {
        ArrayList<Surface> out = new ArrayList<>();
        for (Iterator<WeakReference<Surface>> it = SURFACES.values().iterator(); it.hasNext(); ) {
            Surface view = it.next().get();
            if (view == null) {
                it.remove();
            } else {
                out.add(view);
            }
        }
        return out;
    }

    // -- the light: the phone's tilt turns the highlight of liquid glass, as on iOS

    private static void startTilt(Context context) {
        if (tilt != null) {
            return;
        }
        try {
            sensors = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
            Sensor gravity = sensors == null ? null : sensors.getDefaultSensor(Sensor.TYPE_GRAVITY);
            if (gravity == null) {
                return;
            }
            tilt = new SensorEventListener() {
                @Override
                public void onSensorChanged(SensorEvent event) {
                    // gravity along x leans the light left or right, along y toward the top; smoothed
                    float gx = Math.max(-1f, Math.min(1f, event.values[0] / 9.81f));
                    float gy = Math.max(-1f, Math.min(1f, event.values[1] / 9.81f));
                    float x = -0.55f + gx * 0.7f;
                    float y = -0.85f + (1f - gy) * 0.4f;
                    float length = (float) Math.sqrt(x * x + y * y);
                    if (length < 0.001f) {
                        return;
                    }
                    x /= length;
                    y /= length;
                    float nx = lightX + (x - lightX) * 0.25f;
                    float ny = lightY + (y - lightY) * 0.25f;
                    long now = SystemClock.uptimeMillis();
                    if ((Math.abs(nx - lightX) > 0.004f || Math.abs(ny - lightY) > 0.004f) && now - tiltAt > 33) {
                        lightX = nx;
                        lightY = ny;
                        tiltAt = now;
                        for (Surface view : all()) {
                            if (view.lit()) {
                                view.invalidate();
                            }
                        }
                    }
                }

                @Override
                public void onAccuracyChanged(Sensor sensor, int accuracy) {
                }
            };
            sensors.registerListener(tilt, gravity, SensorManager.SENSOR_DELAY_UI);
        } catch (Throwable t) {
            why = "tilt: " + t;
            tilt = null;
        }
    }

    private static void stopTilt() {
        if (tilt != null && sensors != null) {
            try {
                sensors.unregisterListener(tilt);
            } catch (Throwable ignored) {
            }
        }
        tilt = null;
    }

    private static void refreshTilt(Context context) {
        boolean wanted = false;
        for (Surface view : all()) {
            if (view.lit() && view.isAttachedToWindow() && view.getVisibility() == View.VISIBLE) {
                wanted = true;
                break;
            }
        }
        if (wanted) {
            startTilt(context);
        } else {
            stopTilt();
        }
    }

    // -- the lens, in AGSL: a RenderEffect over the blurred picture, so it bends what is really under the glass

    private static final String LENS =
            "uniform shader img;\n"
            + "uniform float4 box;\n"
            + "uniform float rad;\n"
            + "uniform float edge;\n"
            + "uniform float bend;\n"
            + "float sd(float2 p, float2 b, float r) { float2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }\n"
            + "half4 main(float2 xy) {\n"
            + "  float2 c = (box.xy + box.zw) * 0.5; float2 hb = (box.zw - box.xy) * 0.5; float2 p = xy - c;\n"
            + "  float d = sd(p, hb, rad);\n"
            + "  if (d > 0.0) { return img.eval(xy); }\n"
            + "  float2 e = float2(1.0, 0.0);\n"
            + "  float2 n = float2(sd(p + e.xy, hb, rad) - sd(p - e.xy, hb, rad), sd(p + e.yx, hb, rad) - sd(p - e.yx, hb, rad));\n"
            + "  n = n / max(length(n), 0.0001);\n"
            + "  float t = clamp(1.0 + d / edge, 0.0, 1.0);\n"
            + "  float k = t * t * t;\n"
            + "  float2 uv = xy - n * k * bend;\n"
            + "  half4 col = img.eval(uv);\n"
            + "  col.r = img.eval(uv - n * k * 3.0).r;\n"
            + "  col.b = img.eval(uv + n * k * 3.0).b;\n"
            + "  return col;\n"
            + "}\n";

    // the light on the rim, painted over the glass: bright where the rim faces the light, a faint return opposite
    private static final String SHINE =
            "uniform float4 box;\n"
            + "uniform float rad;\n"
            + "uniform float edge;\n"
            + "uniform float2 light;\n"
            + "uniform float power;\n"
            + "float sd(float2 p, float2 b, float r) { float2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }\n"
            + "half4 main(float2 xy) {\n"
            + "  float2 c = (box.xy + box.zw) * 0.5; float2 hb = (box.zw - box.xy) * 0.5; float2 p = xy - c;\n"
            + "  float d = sd(p, hb, rad);\n"
            + "  float2 e = float2(1.0, 0.0);\n"
            + "  float2 n = float2(sd(p + e.xy, hb, rad) - sd(p - e.xy, hb, rad), sd(p + e.yx, hb, rad) - sd(p - e.yx, hb, rad));\n"
            + "  n = n / max(length(n), 0.0001);\n"
            + "  float near = smoothstep(edge, 0.0, -d);\n"
            + "  float lit = pow(clamp(dot(n, light), 0.0, 1.0), 2.0) * near;\n"
            + "  float back = pow(clamp(dot(n, -light), 0.0, 1.0), 3.0) * near * 0.35;\n"
            + "  float ring = smoothstep(1.6, 0.0, abs(d + 0.8)) * 0.35;\n"
            + "  float a = clamp((lit * 0.55 + back * 0.25 + ring) * power, 0.0, 1.0);\n"
            + "  return half4(a, a, a, a);\n"
            + "}\n";

    /** The glass view. Created and driven only by Glass's static calls. */
    static final class Surface extends View {
        private Material material;
        private int kind;
        private int glassWidth;
        private int glassHeight;
        private float radius;
        private int surface;
        private int text;
        private boolean dark;
        private float strength = 0.5f;
        private float alpha = 1f;
        private int pad;
        private boolean capturing;
        int drawn;  // how many times it drew, for state()

        // Downscale heavy pure-blur glass (bend == 0, e.g. Frosted) to cut GPU blur cost ~8x without visible loss.
        // Lens-refraction glass (Liquid, ColorOS) stays 1:1 to keep sharp edges. Set BLUR_DOWNSCALE = 1 to disable.
        private static final int BLUR_DOWNSCALE = 2;
        private static final float BLUR_DOWNSCALE_MIN_RADIUS = 24f;

        private RenderNode content;
        private int margin;
        private float captureScale = 1f;
        private RenderEffect effect;
        private Object shine;  // RuntimeShader
        private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint shinePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private final RectF layer = new RectF();
        private final Path clip = new Path();
        private LinearGradient field;
        private LinearGradient rim;

        Surface(Context context) {
            super(context);
            setWillNotDraw(false);
            setClickable(false);
            setFocusable(false);
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        }

        boolean lit() {
            return material != null && material.rim >= 1f;
        }

        /** The plain FrameLayout around the glass, and the view the glass shows the children of. */
        ViewGroup holder() {
            return getParent() instanceof ViewGroup ? (ViewGroup) getParent() : null;
        }

        ViewGroup host() {
            ViewGroup holder = holder();
            return holder != null && holder.getParent() instanceof ViewGroup ? (ViewGroup) holder.getParent() : null;
        }

        boolean set(Material material, int kind, int width, int height, float radius, int surface, int text, boolean dark,
                    float strength, float alpha, int pad) {
            boolean geometry = this.material != material || glassWidth != width || glassHeight != height || this.radius != radius
                    || this.pad != pad || Math.abs(this.strength - strength) > 0.001f;
            boolean look = geometry || this.surface != surface || this.text != text || this.dark != dark || Math.abs(this.alpha - alpha) > 0.004f;
            boolean wasLit = lit();
            this.material = material;
            this.kind = kind;
            this.glassWidth = width;
            this.glassHeight = height;
            this.radius = radius;
            this.surface = surface;
            this.text = text;
            this.dark = dark;
            this.strength = strength;
            this.alpha = alpha;
            this.pad = pad;
            if (geometry) {
                effect = null;
                field = null;
                rim = null;
                rect.set(pad, pad, pad + width, pad + height);
                clip.reset();
                clip.addRoundRect(rect, radius, radius, Path.Direction.CW);
            }
            if (wasLit != lit()) {
                refreshTilt(getContext());
            }
            return look;
        }

        // Before every frame: which views are under the glass. The recording follows what they draw on its own (it
        // holds their render nodes), but not a view that appears, disappears or moves into the glass's box: then
        // it records again. Only on such a change, so a still player is not redrawn for nothing.
        private int signature;
        private final ViewTreeObserver.OnPreDrawListener watch = new ViewTreeObserver.OnPreDrawListener() {
            @Override
            public boolean onPreDraw() {
                if (getVisibility() == VISIBLE && host() != null) {
                    int now = underneath(host());
                    if (now != signature) {
                        signature = now;
                        invalidate();
                    }
                }
                return true;
            }
        };

        private int underneath(ViewGroup parent) {
            int hash = 17;
            int me = parent.indexOfChild(holder());
            int left = holder().getLeft() + getLeft();
            int top = holder().getTop() + getTop();
            int right = left + getWidth();
            int bottom = top + getHeight();
            for (int i = 0; i < me; i++) {
                View child = parent.getChildAt(i);
                if (child.getVisibility() != VISIBLE || child.getAlpha() <= 0f || isHolder(child)) {
                    continue;
                }
                float x = child.getLeft() + child.getTranslationX();
                float y = child.getTop() + child.getTranslationY();
                if (x > right || y > bottom || x + child.getWidth() < left || y + child.getHeight() < top) {
                    continue;
                }
                hash = hash * 31 + System.identityHashCode(child);
            }
            return hash;
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            getViewTreeObserver().addOnPreDrawListener(watch);
            refreshTilt(getContext());
        }

        @Override
        protected void onDetachedFromWindow() {
            getViewTreeObserver().removeOnPreDrawListener(watch);
            if (content != null) {
                content.discardDisplayList();
                content = null;
            }
            captureScale = 1f;
            effect = null;
            shine = null;
            super.onDetachedFromWindow();
            refreshTilt(getContext());
        }

        @Override
        protected void onDraw(Canvas canvas) {
            if (material == null || capturing) {
                return;
            }
            drawn++;
            float density = getResources().getDisplayMetrics().density;
            int a255 = (int) (255 * Math.min(1f, alpha));
            shadow(canvas, density, a255);
            boolean live = Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated() && !drawChildBroken && capture(density);
            canvas.save();
            canvas.clipPath(clip);
            if (live) {
                canvas.save();
                canvas.translate(pad - margin, pad - margin);
                if (captureScale != 1f) {
                    canvas.scale(1f / captureScale, 1f / captureScale);
                }
                canvas.drawRenderNode(content);
                canvas.restore();
            } else if (host() != null) {
                // the picture of the cover the backdrop made: right for the base, blind to the views
                View parent = host();
                canvas.translate(-getLeft(), -getTop());
                canvas.drawColor(baseColor);
                Backdrop.replay(canvas, parent.getWidth(), parent.getHeight());
                canvas.translate(getLeft(), getTop());
            }
            overlay(canvas, density, a255);
            canvas.restore();
            edge(canvas, density, a255);
        }

        /** Records what is under the glass into content and gives it the material's effect. False: it cannot. */
        private boolean capture(float density) {
            ViewGroup parent = host();
            if (parent == null) {
                return false;
            }
            try {
                if (drawChild == null) {
                    drawChild = ViewGroup.class.getDeclaredMethod("drawChild", Canvas.class, View.class, long.class);
                    drawChild.setAccessible(true);
                }
                float blur = material.blur * density * (0.4f + 1.2f * strength);
                int bend = Math.round(material.bend * density);
                int wanted = Math.round(blur * 2f) + bend + 2;
                if (wanted != margin) {
                    margin = wanted;
                    effect = null;
                }
                float scale = (BLUR_DOWNSCALE > 1 && bend == 0 && blur >= BLUR_DOWNSCALE_MIN_RADIUS)
                        ? (1f / BLUR_DOWNSCALE) : 1f;
                if (scale != captureScale) {
                    captureScale = scale;
                    effect = null;
                }
                int left = holder().getLeft() + getLeft() + pad - margin;
                int top = holder().getTop() + getTop() + pad - margin;
                int width = glassWidth + 2 * margin;
                int height = glassHeight + 2 * margin;
                int rw = Math.max(1, Math.round(width * scale));
                int rh = Math.max(1, Math.round(height * scale));
                if (content == null) {
                    content = new RenderNode("sculptGlass");
                }
                content.setPosition(0, 0, rw, rh);
                RecordingCanvas rc = content.beginRecording(rw, rh);
                capturing = true;
                try {
                    if (scale != 1f) {
                        rc.scale(scale, scale);
                    }
                    rc.translate(-left, -top);
                    rc.drawColor(baseColor);
                    Backdrop.replay(rc, parent.getWidth(), parent.getHeight());
                    long time = getDrawingTime();
                    int me = parent.indexOfChild(holder());
                    layer.set(left, top, left + width, top + height);
                    for (int i = 0; i < me; i++) {
                        View child = parent.getChildAt(i);
                        if (child.getVisibility() != VISIBLE || isHolder(child) || child.getAlpha() <= 0f) {
                            continue;
                        }
                        float x = child.getLeft() + child.getTranslationX();
                        float y = child.getTop() + child.getTranslationY();
                        if (x > layer.right || y > layer.bottom || x + child.getWidth() < layer.left || y + child.getHeight() < layer.top) {
                            continue;
                        }
                        drawChild.invoke(parent, rc, child, time);
                    }
                } finally {
                    capturing = false;
                    content.endRecording();
                }
                if (effect == null) {
                    effect = effect(blur * scale, bend, density);
                    content.setRenderEffect(effect);
                }
                why = "live";
                return true;
            } catch (Throwable t) {
                drawChildBroken = true;
                why = "capture: " + t;
                return false;
            }
        }

        private RenderEffect effect(float blur, int bend, float density) {
            RenderEffect fx = RenderEffect.createBlurEffect(Math.max(0.5f, blur), Math.max(0.5f, blur), Shader.TileMode.CLAMP);
            if (material.saturation != 1f || material.brightness != 1f) {
                ColorMatrix matrix = new ColorMatrix();
                matrix.setSaturation(material.saturation);
                if (material.brightness != 1f) {
                    ColorMatrix light = new ColorMatrix();
                    light.setScale(material.brightness, material.brightness, material.brightness, 1f);
                    matrix.postConcat(light);
                }
                fx = RenderEffect.createColorFilterEffect(new ColorMatrixColorFilter(matrix), fx);
            }
            if (bend > 0 && Build.VERSION.SDK_INT >= 33) {
                try {
                    RuntimeShader lens = new RuntimeShader(LENS);
                    lens.setFloatUniform("box", margin, margin, margin + glassWidth, margin + glassHeight);
                    lens.setFloatUniform("rad", radius);
                    lens.setFloatUniform("edge", material.edge * density);
                    lens.setFloatUniform("bend", bend);
                    fx = RenderEffect.createChainEffect(RenderEffect.createRuntimeShaderEffect(lens, "img"), fx);
                } catch (Throwable t) {
                    why = "lens: " + t;
                }
            }
            return fx;
        }

        /** Tint, grain, the field of light and the tilting highlight, inside the glass. */
        private void overlay(Canvas canvas, float density, int a255) {
            float amount = dark ? material.tintDark : material.tintLight;
            int tint = material.milky && !dark ? Color.argb((int) (a255 * amount), 255, 255, 255)
                    : (surface & 0x00ffffff) | (((int) (a255 * amount)) << 24);
            fill.setShader(null);
            fill.setColor(tint);
            canvas.drawRect(rect, fill);
            if (material.grain > 0f) {
                Backdrop.grainOver(canvas, rect.left, rect.top, rect.right, rect.bottom, material.grain * alpha);
            }
            if (material.field > 0f) {
                // ColorOS's light field: a soft light falling across the glass from its lit corner
                if (field == null) {
                    field = new LinearGradient(rect.left, rect.top, rect.left + rect.width() * 0.6f, rect.bottom,
                            Color.argb((int) (255 * material.field), 255, 255, 255), Color.TRANSPARENT, Shader.TileMode.CLAMP);
                }
                fill.setShader(field);
                fill.setAlpha(a255);
                canvas.drawRect(rect, fill);
                fill.setShader(null);
            }
            if (material.rim >= 1f && Build.VERSION.SDK_INT >= 33) {
                try {
                    if (shine == null) {
                        shine = new RuntimeShader(SHINE);
                    }
                    RuntimeShader s = (RuntimeShader) shine;
                    s.setFloatUniform("box", rect.left, rect.top, rect.right, rect.bottom);
                    s.setFloatUniform("rad", radius);
                    s.setFloatUniform("edge", material.edge * density);
                    s.setFloatUniform("light", lightX, lightY);
                    s.setFloatUniform("power", (dark ? 0.8f : 1f) * alpha);
                    shinePaint.setShader(s);
                    canvas.drawRect(rect, shinePaint);
                } catch (Throwable t) {
                    why = "shine: " + t;
                }
            }
        }

        /** The edge: a hairline (frosted), a lit rim (ColorOS, liquid before Android 13), the contour glow (ColorOS). */
        private void edge(Canvas canvas, float density, int a255) {
            if (material.rim <= 0f) {
                return;
            }
            if (radius <= 0f) {
                fill.setShader(null);
                fill.setColor((text & 0x00ffffff) | (((int) (a255 * material.rim)) << 24));
                canvas.drawRect(rect.left, rect.top, rect.right, rect.top + Math.max(1f, density * 0.5f), fill);
                return;
            }
            stroke.setStyle(Paint.Style.STROKE);
            if (material.glow > 0f) {
                // contour glow: widening, fading outlines just outside the glass
                stroke.setShader(null);
                for (int i = 4; i >= 1; i--) {
                    float w = i * 1.6f * density;
                    stroke.setStrokeWidth(w);
                    stroke.setColor(Color.argb((int) (a255 * material.glow * 0.18f * (5 - i) / 4f), 255, 255, 255));
                    layer.set(rect.left - w / 2f, rect.top - w / 2f, rect.right + w / 2f, rect.bottom + w / 2f);
                    canvas.drawRoundRect(layer, radius + w / 2f, radius + w / 2f, stroke);
                }
            }
            if (material.rim < 1f || Build.VERSION.SDK_INT < 33) {
                if (rim == null) {
                    rim = new LinearGradient(0, rect.top, 0, rect.bottom, Color.argb(150, 255, 255, 255),
                            Color.argb(25, 255, 255, 255), Shader.TileMode.CLAMP);
                }
                stroke.setStrokeWidth(Math.max(1f, density));
                stroke.setShader(rim);
                stroke.setAlpha((int) (a255 * Math.min(1f, material.rim + 0.2f)));
                float half = stroke.getStrokeWidth() / 2f;
                layer.set(rect.left + half, rect.top + half, rect.right - half, rect.bottom - half);
                canvas.drawRoundRect(layer, radius - half, radius - half, stroke);
                stroke.setShader(null);
            }
        }

        /** A floating glass casts a soft shadow: layers that grow and fade, no blur needed. */
        private void shadow(Canvas canvas, float density, int a255) {
            if (material.shadow <= 0f || radius <= 0f) {
                return;
            }
            float peak = material.shadow * (dark ? 0.36f : 0.18f) * a255 / 255f;
            int layers = 6;
            fill.setShader(null);
            for (int i = layers; i >= 1; i--) {
                float grow = i * 2f * density - 2f * density;
                float drop = 3f * density;
                fill.setColor(Color.argb((int) (255 * peak / layers), 0, 0, 0));
                layer.set(rect.left - grow, rect.top - grow + drop, rect.right + grow, rect.bottom + grow + drop);
                canvas.drawRoundRect(layer, radius + grow, radius + grow, fill);
            }
        }
    }
}
