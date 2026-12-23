// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.ColorFilter;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.util.Log;
import android.view.Choreographer;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.PathInterpolator;
import android.widget.ImageView;
import android.widget.TextView;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;

/**
 * The way from one song's colors to the next one's (P-220). Everything is painted once, in its final colors, and this
 * class leads what shows there from what it was: words, icons, plates, the client's own views and our drawings (to).
 * The client went the whole way on each frame, and Python after it: 10 steps of 15 to 30 ms, right as a swiped cover
 * lands.
 *
 * A pass is open() ... close(): what is painted between them starts from its color at open(). Somebody else's new color
 * on the way wins: such a view is let go. UI thread only.
 */
public final class Tint implements Choreographer.FrameCallback {
    /** One of our own colors: how it is put where the drawing takes it from. */
    interface Set {
        void set(int color);
    }

    private static final long LASTS_MS = 450, STEP_MS = 15;  // as long as the client's own change of colors
    private static final int TEXT = 0, ICON = 1, PLATE = 2, OWN = 3, CLIENT = 4;
    private static final PathInterpolator EASE = new PathInterpolator(0.25f, 0.1f, 0.25f, 1f);
    private static final Tint TICK = new Tint();

    private static final ArrayList<Item> ITEMS = new ArrayList<>();
    private static final IdentityHashMap<Object, int[]> TEXTS = new IdentityHashMap<>();
    private static final IdentityHashMap<Object, ColorFilter> ICONS = new IdentityHashMap<>();
    private static final IdentityHashMap<View, Drawable> GROUNDS = new IdentityHashMap<>();
    private static final IdentityHashMap<Drawable, int[]> PLATES = new IdentityHashMap<>();
    private static final Map<Object, Object[]> SHOWN = new WeakHashMap<>();  // a client's view -> its colors now
    private static final List<XC_MethodHook.Unhook> HOOKS = new ArrayList<>();
    private static WeakReference<View> root = new WeakReference<>(null);
    private static boolean open, posted, setting;

    private Tint() {
    }

    private static final class Item {
        int kind;
        Object owner;  // the view, the drawable, or the name of our own color
        int from, to, now;
        int[] fromAll, toAll, nowAll;  // PLATE: a gradient has several
        PorterDuff.Mode mode;
        ColorFilter filter;
        Set set;
        Method method;
        Object[] fromArgs, toArgs;
        long start;

        /** False: somebody painted it since in another color, it is theirs (the same goal again: the way goes on). */
        boolean step(float t) throws Throwable {
            int color = blend(from, to, t);
            switch (kind) {
                case TEXT:
                    TextView text = (TextView) owner;
                    int shows = text.getCurrentTextColor();
                    if (shows != now && shows != to) {
                        return false;
                    }
                    if (color != shows) {
                        text.setTextColor(color);
                    }
                    break;
                case ICON:
                    ImageView icon = (ImageView) owner;
                    ColorFilter has = icon.getColorFilter();
                    if (has != filter && (has == null || !has.equals(new PorterDuffColorFilter(to, mode)))) {
                        return false;
                    }
                    if (color != now || has != filter) {
                        icon.setColorFilter(filter = new PorterDuffColorFilter(color, mode));
                    }
                    break;
                case PLATE:
                    int[] had = plate((Drawable) owner);
                    if (!Arrays.equals(had, nowAll) && !Arrays.equals(had, toAll)) {
                        return false;
                    }
                    nowAll = blend(fromAll, toAll, t);
                    if (!Arrays.equals(had, nowAll)) {
                        paint((Drawable) owner, nowAll);
                    }
                    break;
                case OWN:
                    set.set(color);
                    break;
                default:
                    Object[] args = blend(fromArgs, toArgs, t);
                    SHOWN.put(owner, args);
                    setting = true;
                    try {
                        XposedBridge.invokeOriginalMethod(method, owner, args.clone());
                    } finally {
                        setting = false;
                    }
            }
            now = color;
            return true;
        }
    }

    /** The client's views that take their colors in one call of numbers (their setColors and the like). "" or why not. */
    public static String install(Class<?>[] types, String[] names) {
        uninstall();
        StringBuilder missing = new StringBuilder();
        for (int i = 0; i < types.length; i++) {
            boolean found = false;
            for (Class<?> type = types[i]; type != null && !found; type = type.getSuperclass()) {
                for (Method method : type.getDeclaredMethods()) {
                    if (method.getName().equals(names[i]) && numbers(method)) {
                        method.setAccessible(true);
                        hook(method, types[i]);
                        found = true;
                    }
                }
            }
            if (!found) {
                missing.append(types[i].getSimpleName()).append('.').append(names[i]).append(' ');
            }
        }
        return missing.toString();
    }

    private static boolean numbers(Method method) {
        for (Class<?> type : method.getParameterTypes()) {
            if (type != int.class && type != int[].class && type != boolean.class) {
                return false;
            }
        }
        return method.getParameterTypes().length > 0;
    }

    private static void hook(final Method method, final Class<?> type) {
        HOOKS.add(XposedBridge.hookMethod(method, new XC_MethodHook(-9000) {  // after the plugin's own words on the colors
            @Override
            public void afterHookedMethod(MethodHookParam param) {
                Object owner = param.thisObject;
                if (setting || !type.isInstance(owner)) {
                    return;
                }
                drop(CLIENT, owner);
                Object[] was = SHOWN.get(owner), now = copy(param.args);
                if (!open || was == null || same(was, now) || owner instanceof View && !((View) owner).isShown()) {
                    SHOWN.put(owner, now);
                    return;
                }
                Item item = add(CLIENT, owner, 0, 0);
                item.method = method;
                item.fromArgs = was;
                item.toArgs = now;
            }
        }));
    }

    public static void uninstall() {
        finish();
        for (XC_MethodHook.Unhook hook : HOOKS) {
            try {
                hook.unhook();
            } catch (Throwable ignored) {
            }
        }
        HOOKS.clear();
        SHOWN.clear();
    }

    // -- the sheet's own colors, which its layout reads as it draws

    private static Object fromColors, toColors, shownColors;
    private static Method blendColors;

    /** The PlayerColors to draw the player with now; null: the sheet's own. */
    static Object colors() {
        return shownColors;
    }

    /** was: a copy of the PlayerColors the player was drawn with; now: the new ones. */
    static void lead(Object was, Object now) {
        fromColors = toColors = shownColors = null;
        if (was == null || now == null) {
            return;
        }
        try {
            if (blendColors == null) {
                blendColors = now.getClass().getMethod("blend", now.getClass(), now.getClass(), float.class);
            }
            Object shown = now.getClass().getMethod("copy").invoke(was);
            fromColors = was;
            toColors = now.getClass().getMethod("copy").invoke(now);
            shownColors = shown;
            colorsStart = 0;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "tint: no blend: " + e);
        }
    }

    private static long colorsStart;

    private static void stepColors(long now) {
        if (shownColors == null) {
            return;
        }
        if (colorsStart == 0) {
            colorsStart = now;
        }
        float raw = (now - colorsStart) / (float) LASTS_MS;
        if (raw >= 1f) {
            fromColors = toColors = shownColors = null;
            return;
        }
        try {
            blendColors.invoke(shownColors, fromColors, toColors, EASE.getInterpolation(raw));
        } catch (Throwable e) {
            fromColors = toColors = shownColors = null;
            Log.w("SculptPlayer", "tint: " + e);
        }
    }

    // -- a pass

    static void open(View player) {
        clear();
        root = new WeakReference<>(player);
        if (player.isShown()) {
            look(player.getRootView());
        }
        open = true;
    }

    private static void clear() {
        TEXTS.clear();
        ICONS.clear();
        GROUNDS.clear();
        PLATES.clear();
    }

    /** The colors of everything that shows now. */
    private static void look(View view) {
        if (view.getVisibility() != View.VISIBLE || view.getAlpha() <= 0f) {
            return;
        }
        if (view instanceof TextView) {
            TextView text = (TextView) view;
            if (text.length() > 0) {
                TEXTS.put(text, new int[] {text.getCurrentTextColor()});
            }
        } else if (view instanceof ImageView) {
            ColorFilter filter = ((ImageView) view).getColorFilter();
            if (filter instanceof PorterDuffColorFilter) {
                ICONS.put(view, filter);
            }
        }
        Drawable ground = view.getBackground();
        if (ground != null) {
            GROUNDS.put(view, ground);
            plates(ground, 0);
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = group.getChildCount() - 1; i >= 0; i--) {
                View child = group.getChildAt(i);
                if (child != null) {
                    look(child);
                }
            }
        }
    }

    private static void plates(Drawable ground, int depth) {
        if (ground instanceof LayerDrawable && depth < 3) {
            LayerDrawable layers = (LayerDrawable) ground;
            for (int i = layers.getNumberOfLayers() - 1; i >= 0; i--) {
                if (layers.getDrawable(i) != null) {
                    plates(layers.getDrawable(i), depth + 1);
                }
            }
            return;
        }
        int[] color = plate(ground);
        if (color != null) {
            PLATES.put(ground, color);
        }
    }

    /** A plate's color (a gradient's colors), or null: a picture, somebody's own drawing. */
    private static int[] plate(Drawable drawable) {
        if (drawable instanceof ColorDrawable) {
            return new int[] {((ColorDrawable) drawable).getColor()};
        }
        if (drawable instanceof GradientDrawable) {
            int[] several = ((GradientDrawable) drawable).getColors();
            if (several != null) {
                return several;
            }
            android.content.res.ColorStateList color = ((GradientDrawable) drawable).getColor();
            return color == null || color.isStateful() ? null : new int[] {color.getDefaultColor()};
        }
        return null;
    }

    private static void paint(Drawable drawable, int[] colors) {
        if (drawable instanceof ColorDrawable) {
            ((ColorDrawable) drawable).setColor(colors[0]);
        } else if (((GradientDrawable) drawable).getColors() != null) {
            ((GradientDrawable) drawable).setColors(colors);
        } else {
            ((GradientDrawable) drawable).setColor(colors[0]);
        }
    }

    /** What was painted since open() goes back to its old color and starts for the new one. */
    static void close() {
        if (!open) {
            return;
        }
        open = false;
        try {
            for (Map.Entry<Object, int[]> entry : TEXTS.entrySet()) {
                TextView text = (TextView) entry.getKey();
                int now = text.getCurrentTextColor(), was = entry.getValue()[0];
                if (now != was && !text.getTextColors().isStateful()) {
                    add(TEXT, text, was, now);
                    text.setTextColor(was);
                }
            }
            for (Map.Entry<Object, ColorFilter> entry : ICONS.entrySet()) {
                ImageView icon = (ImageView) entry.getKey();
                ColorFilter now = icon.getColorFilter(), was = entry.getValue();
                if (now == was || now == null || now.equals(was)) {
                    continue;
                }
                PorterDuff.Mode mode = mode(now);
                if (mode != null && mode == mode(was)) {
                    Item item = add(ICON, icon, color(was, mode), color(now, mode));
                    item.mode = mode;
                    item.filter = was;
                    icon.setColorFilter(was);
                }
            }
            for (Map.Entry<View, Drawable> entry : GROUNDS.entrySet()) {
                Drawable now = entry.getKey().getBackground(), was = entry.getValue();
                if (now == was) {
                    turn(now, 0);
                } else if (now != null) {
                    lead(now, PLATES.get(was), plate(now));  // a new plate in the old one's place
                }
            }
            for (Item item : ITEMS) {
                if (item.kind == CLIENT && item.start == 0) {
                    item.step(0f);
                }
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "tint", e);
        }
        clear();
        if (running() && !posted) {
            posted = true;
            Choreographer.getInstance().postFrameCallback(TICK);
        }
    }

    private static void turn(Drawable ground, int depth) {
        if (ground instanceof LayerDrawable && depth < 3) {
            LayerDrawable layers = (LayerDrawable) ground;
            for (int i = layers.getNumberOfLayers() - 1; i >= 0; i--) {
                if (layers.getDrawable(i) != null) {
                    turn(layers.getDrawable(i), depth + 1);
                }
            }
            return;
        }
        lead(ground, PLATES.get(ground), plate(ground));
    }

    private static void lead(Drawable plate, int[] was, int[] now) {
        if (was == null || now == null || was.length != now.length || Arrays.equals(was, now)) {
            return;
        }
        Item item = add(PLATE, plate, 0, 0);
        item.fromAll = item.nowAll = was;
        item.toAll = now;
        paint(plate, was);
    }

    /** One of our own drawings gets a new color: at once, or in a pass over the same time as everything else.
     *  name: this color's own, the same at each call. */
    static void to(Object name, int now, int next, Set set) {
        for (Item item : ITEMS) {
            if (!open && item.kind == OWN && item.to == next && item.owner.equals(name)) {
                return;  // on its way there
            }
        }
        drop(OWN, name);
        if (!open || now == next) {
            set.set(next);
        } else {
            add(OWN, name, now, next).set = set;
        }
    }

    /** That one of our own colors is not led any more. */
    static void drop(Object name) {
        drop(OWN, name);
    }

    private static Item add(int kind, Object owner, int from, int to) {
        drop(kind, owner);
        Item item = new Item();
        item.kind = kind;
        item.owner = owner;
        item.from = item.now = from;
        item.to = to;
        ITEMS.add(item);
        return item;
    }

    private static void drop(int kind, Object owner) {
        for (int i = ITEMS.size() - 1; i >= 0; i--) {
            Item item = ITEMS.get(i);
            if (item.kind == kind && (item.owner == owner || kind == OWN && item.owner.equals(owner))) {
                ITEMS.remove(i);
            }
        }
    }

    // -- the way

    private static long steppedAt;

    @Override
    public void doFrame(long nanos) {
        posted = false;
        View player = root.get();
        if (player == null || !player.isAttachedToWindow()) {
            finish();
            return;
        }
        long now = nanos / 1000000L;
        if (Pace.due(now, steppedAt, STEP_MS)) {
            steppedAt = now;
            stepColors(now);
            for (int i = ITEMS.size() - 1; i >= 0; i--) {
                Item item = ITEMS.get(i);
                if (item.start == 0) {
                    item.start = now;
                }
                float raw = Math.min(1f, (now - item.start) / (float) LASTS_MS);
                if (!step(item, raw >= 1f ? 1f : EASE.getInterpolation(raw)) || raw >= 1f) {
                    ITEMS.remove(item);
                }
            }
            player.invalidate();  // the glow, the line and our drawings are painted with it
        }
        if (running()) {
            posted = true;
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    private static boolean step(Item item, float t) {
        try {
            return item.step(t);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "tint: " + e);
            return false;
        }
    }

    /** Everything gets where it was going, at once. */
    public static void finish() {
        open = false;
        fromColors = toColors = shownColors = null;
        ArrayList<Item> left = new ArrayList<>(ITEMS);
        ITEMS.clear();
        for (Item item : left) {
            step(item, 1f);
        }
        clear();
        root = new WeakReference<>(null);
    }

    static boolean running() {
        return !ITEMS.isEmpty() || shownColors != null;
    }

    // -- colors

    static int blend(int from, int to, float t) {
        if (t <= 0f) {
            return from;
        }
        if (t >= 1f) {
            return to;
        }
        int color = 0;
        for (int shift = 24; shift >= 0; shift -= 8) {
            int a = from >>> shift & 255, b = to >>> shift & 255;
            color |= Math.round(a + (b - a) * t) << shift;
        }
        return color;
    }

    static Object[] blend(Object[] from, Object[] to, float t) {
        Object[] args = to.clone();
        for (int i = 0; i < args.length; i++) {
            if (to[i] instanceof Integer) {
                args[i] = blend((Integer) from[i], (Integer) to[i], t);
            } else if (to[i] instanceof int[]) {
                args[i] = blend((int[]) from[i], (int[]) to[i], t);
            }
        }
        return args;
    }

    static int[] blend(int[] from, int[] to, float t) {
        int[] out = to.clone();
        for (int i = 0; i < Math.min(from.length, to.length); i++) {
            out[i] = blend(from[i], to[i], t);
        }
        return out;
    }

    private static Object[] copy(Object[] args) {
        Object[] out = args.clone();
        for (int i = 0; i < out.length; i++) {
            if (out[i] instanceof int[]) {
                out[i] = ((int[]) out[i]).clone();
            }
        }
        return out;
    }

    private static boolean same(Object[] a, Object[] b) {
        return Arrays.deepEquals(a, b);
    }

    private static final PorterDuff.Mode[] MODES = {PorterDuff.Mode.SRC_IN, PorterDuff.Mode.SRC_ATOP, PorterDuff.Mode.MULTIPLY};

    /** A filter does not tell its color in the open, but its hashCode is 31 * mode + color, and equals proves it. */
    private static PorterDuff.Mode mode(ColorFilter filter) {
        for (PorterDuff.Mode mode : MODES) {
            if (filter instanceof PorterDuffColorFilter && new PorterDuffColorFilter(color(filter, mode), mode).equals(filter)) {
                return mode;
            }
        }
        return null;
    }

    private static int color(ColorFilter filter, PorterDuff.Mode mode) {
        return filter.hashCode() - 31 * mode.hashCode();
    }
}
