package sculpt;

import android.animation.ValueAnimator;
import android.graphics.RectF;
import android.os.Handler;
import android.os.SystemClock;
import android.view.Choreographer;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.AnimationUtils;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.LinkedHashMap;

/** Lets tests/touch.py drive the player's real Java: a line in, a line out; while Java asks Python something, Python may
 *  send lines of its own before it answers. */
public final class Rig {
    public static final class Sheet {
        public int mode;
        public float modeProgress;

        public boolean dispatchTouchEvent(MotionEvent event) { return false; }
        public boolean isSwipeDismissArea(float x, float y) { return true; }
    }

    public static final class Cover extends View {
        public RectF rect = new RectF(0, 0, 0, 0);

        public RectF getCoverRect() { return rect; }

        @Override
        public boolean dispatchTouchEvent(MotionEvent event) { return super.dispatchTouchEvent(event); }
    }

    private static final BufferedReader IN = new BufferedReader(new InputStreamReader(System.in));
    private static final LinkedHashMap<String, View> VIEWS = new LinkedHashMap<>();
    private static final Sheet SHEET = new Sheet();
    private static MotionEvent now;

    public static void note(String text) { System.out.println("note " + text); }

    private static final Handler.Callback PYTHON = message -> {
        MotionEvent event = (MotionEvent) message.obj;
        System.out.println("ask " + message.what + " " + message.arg1 + (event == null ? "" : " " + event.getActionMasked()
                + " " + event.getRawX() + " " + event.getRawY() + " " + event.getEventTime()));
        return serve();
    };

    public static void main(String[] args) throws Exception {
        String why = Touch.install(Sheet.class.getDeclaredMethod("dispatchTouchEvent", MotionEvent.class),
                Sheet.class.getDeclaredMethod("isSwipeDismissArea", float.class, float.class));
        why += CoverTouch.install(Cover.class.getDeclaredMethod("dispatchTouchEvent", MotionEvent.class));
        System.out.println("ready " + why);
        serve();
    }

    /** Lines until an answer comes; its value. */
    private static boolean serve() {
        try {
            for (String line = IN.readLine(); line != null; line = IN.readLine()) {
                String[] words = line.split(" ");
                if (words[0].equals("answer")) {
                    return words[1].equals("1");
                }
                System.out.println("done " + one(words));
            }
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
        System.exit(0);
        return false;
    }

    private static String one(String[] words) throws Exception {
        try {
            switch (words[0]) {
                case "view": {
                    View made = words[1].equals("cover") ? new Cover() : words[2].equals("group") ? new ViewGroup() : new View();
                    made.name = words[1];
                    made.x = Float.parseFloat(words[3]);
                    made.y = Float.parseFloat(words[4]);
                    made.w = Integer.parseInt(words[5]);
                    made.h = Integer.parseInt(words[6]);
                    if (made instanceof Cover) {
                        ((Cover) made).rect = new RectF(0, 0, made.w, made.h);
                    }
                    VIEWS.put(made.name, made);
                    return "";
                }
                case "sheet":
                    SHEET.mode = Integer.parseInt(words[1]);
                    SHEET.modeProgress = SHEET.mode == 1 ? 1f : 0f;
                    return "";
                case "header":
                    ((ViewGroup) VIEWS.get("layout")).headerBottom = Integer.parseInt(words[1]);
                    return "";
                case "event": {
                    now = new MotionEvent(Integer.parseInt(words[1]), Float.parseFloat(words[2]), Float.parseFloat(words[3]),
                            Long.parseLong(words[4]));
                    SystemClock.now = now.getEventTime();
                    XC_MethodHook.MethodHookParam param = param(now);
                    XposedBridge.HOOKS.get("Sheet.dispatchTouchEvent").beforeHookedMethod(param);
                    return (param.set ? "1" : "0") + " " + now.getActionMasked();
                }
                case "over": {  // a touch of one view, by its own coordinates or, the card's, the screen's
                    View view = VIEWS.get(words[1]);
                    MotionEvent event = new MotionEvent(Integer.parseInt(words[2]), Float.parseFloat(words[3]),
                            Float.parseFloat(words[4]), Long.parseLong(words[5]));
                    if (view.listener != null) {
                        return view.listener.onTouch(view, event) ? "1" : "0";
                    }
                    XC_MethodHook.MethodHookParam param = param(event);
                    param.thisObject = view;
                    XposedBridge.HOOKS.get("Cover.dispatchTouchEvent").beforeHookedMethod(param);
                    return param.set ? "1" : "0";
                }
                case "area": {
                    XC_MethodHook.MethodHookParam param = param(Float.parseFloat(words[1]), Float.parseFloat(words[2]));
                    XC_MethodHook hook = XposedBridge.HOOKS.get("Sheet.isSwipeDismissArea");
                    hook.beforeHookedMethod(param);
                    if (!param.set) {
                        param.setResult(words[3].equals("1"));
                    }
                    hook.afterHookedMethod(param);
                    return String.valueOf(param.getResult());
                }
                case "act":
                    now.setAction(Integer.parseInt(words[1]));
                    return "";
                case "motion":
                    MotionChecks.run();
                    return "ok";
                case "frames":
                    for (int i = 0; i < Integer.parseInt(words[1]); i++) {
                        Choreographer.getInstance().frame((i + 1) * 8_333_333L);
                    }
                    return String.valueOf(Choreographer.getInstance().pending());
                case "tick":
                    SystemClock.now += Long.parseLong(words[1]);
                    ValueAnimator.tick(Long.parseLong(words[1]));
                    Handler.tick(Long.parseLong(words[1]));
                    return String.valueOf(ValueAnimator.running());
                case "dump": {
                    StringBuilder out = new StringBuilder();
                    for (View view : VIEWS.values()) {
                        out.append(view.name).append('=').append(view.tx).append(',').append(view.ty).append(',').append(view.alpha)
                                .append(',').append(view.seen).append(',').append(view.clip).append(',').append(view.sx).append(';');
                    }
                    return out + "shift=" + Frame.shift + ";morph=" + (Morph.now ? Morph.share : "-") + ";light=" + TabLight.at;
                }
                case "pace":
                    return pace(Double.parseDouble(words[1]), Long.parseLong(words[2]));
                case "nocover":
                    return noCover(words);
                case "slots":
                    return slots(words);
                case "flicker":
                    return flicker(words[1], Integer.parseInt(words[2]));
                case "do":
                    return shown(call(VIEWS.get(words[1]).getClass(), VIEWS.get(words[1]), words[2], words, 3));
                case "call":
                    return shown(call(Class.forName(words[1]), null, words[2], words, 3));
                default:
                    throw new IllegalArgumentException(words[0]);
            }
        } catch (InvocationTargetException e) {
            throw new RuntimeException(e.getCause());
        }
    }

    private static XC_MethodHook.MethodHookParam param(Object... args) {
        XC_MethodHook.MethodHookParam param = new XC_MethodHook.MethodHookParam();
        param.thisObject = SHEET;
        param.args = args;
        return param;
    }

    private static String shown(Object value) {
        if (value instanceof float[]) {
            StringBuilder out = new StringBuilder();
            for (float each : (float[]) value) {
                out.append(out.length() > 0 ? "," : "").append(each);
            }
            return out.toString();
        }
        return String.valueOf(value);
    }

    private static Object call(Class<?> cls, Object target, String name, String[] words, int from) throws Exception {
        Object[] args = new Object[words.length - from];
        for (int i = 0; i < args.length; i++) {
            args[i] = value(words[i + from]);
        }
        for (Method method : cls.getMethods()) {
            if (method.getName().equals(name) && method.getParameterCount() == args.length) {
                method.setAccessible(true);
                return method.invoke(target, args);  // the wrong type of an argument fails here as it does on the phone
            }
        }
        throw new NoSuchMethodException(cls + "." + name + "/" + args.length);
    }

    private static Object value(String word) {
        String rest = word.substring(2);
        switch (word.charAt(0)) {
            case 'i':
                return Integer.parseInt(rest);
            case 'f':
                return Float.parseFloat(rest);
            case 'b':
                return rest.equals("1");
            case 's':
                return SHEET;
            case 'p':
                return PYTHON;
            case 'n':
                return null;
            case 'v':
                return find(rest);
            case 'F': {
                String[] each = rest.split(",");
                float[] out = new float[each.length];
                for (int i = 0; i < out.length; i++) {
                    out[i] = Float.parseFloat(each[i]);
                }
                return out;
            }
            case 'V': {
                String[] each = rest.isEmpty() ? new String[0] : rest.split(",");
                View[] out = new View[each.length];
                for (int i = 0; i < out.length; i++) {
                    out[i] = find(each[i]);
                }
                return out;
            }
            default:
                throw new IllegalArgumentException(word);
        }
    }

    private static View find(String name) {
        View view = VIEWS.get(name);
        if (view == null) {
            throw new IllegalArgumentException("no view " + name);
        }
        return view;
    }

    /** A second of a screen of hz with a view that draws itself every least ms: "frames, the longest wait in vsyncs, the
     * shortest". */
    /** Six seconds of a made video, 30 frames a second, hz: flashes (or passes of the bright stripe) a second. */
    private static String noCover(String[] words) {
        NoCover share = new NoCover();
        StringBuilder out = new StringBuilder();
        long now = 1000;
        for (int i = 1; i < words.length; i += 6) {
            now += Long.parseLong(words[i + 5]);
            out.append(share.at(Integer.parseInt(words[i]), words[i + 1].equals("1"), Integer.parseInt(words[i + 2]), words[i + 3].equals("1"),
                    Float.parseFloat(words[i + 4]), now)).append(' ');
        }
        return out.toString().trim();
    }

    private static String flicker(String video, int hz) {
        Flicker flicker = new Flicker();
        int[] colors = new int[Flicker.W * Flicker.H];
        for (int frame = 0; frame < 180; frame++) {
            double turn = frame / 30.0 * hz % 1;
            boolean lit = turn >= 0.5;
            for (int i = 0; i < colors.length; i++) {
                int x = i % Flicker.W, y = i / Flicker.W, level = 40;
                switch (video) {
                    case "strobe": level = lit ? 230 : 20; break;
                    case "corner": level = lit && x < 8 && y < 8 ? 255 : 20; break;
                    case "faint": level = lit ? 90 : 60; break;
                    case "fade": level = (int) (255 * Math.abs(2 * turn - 1)); break;
                    case "moving": level = Math.abs(y - turn * Flicker.H) < 3 ? 255 : 20; break;
                    default: break;
                }
                colors[i] = "red".equals(video) ? (lit ? 0xE00000 : 0x101010) : level << 16 | level << 8 | level;
            }
            if (flicker.add(1000 + Math.round(frame * 1000 / 30.0), colors)) {
                return String.valueOf(frame / 30.0);
            }
        }
        return "-1";
    }

    private static Slots slots;

    /** "slots new 0 10 14 20 ..." (start and size of each card), then "take 1", "at 30", "let 0 1", "run 0.5": who stands
     *  on each place, then where each card is. */
    private static String slots(String[] words) {
        float number = words.length > 2 ? Float.parseFloat(words[2]) : 0f;
        boolean said = false;
        switch (words[1]) {
            case "new": {
                int count = (words.length - 2) / 2;
                float[] start = new float[count], size = new float[count];
                for (int i = 0; i < count; i++) {
                    start[i] = Float.parseFloat(words[2 + 2 * i]);
                    size[i] = Float.parseFloat(words[3 + 2 * i]);
                }
                slots = new Slots(start, size, 4f);
                break;
            }
            case "take": slots.take((int) number); break;
            case "at": said = slots.drag(number); break;
            case "let": slots.let(number, "1".equals(words[3])); break;
            case "under": return "" + slots.under(number);
            default:
                for (int frame = 0; frame < number * 120; frame++) {
                    said = slots.step(1f / 120f);
                }
        }
        StringBuilder out = new StringBuilder(said ? "1 " : "0 ");
        for (int card : slots.order()) {
            out.append(card);
        }
        for (int i = 0; i < slots.count; i++) {
            out.append(' ').append(Math.round(slots.at(i)));
        }
        return out.toString();
    }

    private static String pace(double hz, long least) {
        final Pace pace = new Pace();
        final int[] drawn = {0};
        View view = new View() {
            @Override
            public void invalidate() {
                drawn[0]++;
                pace.next(this, Pace.frame(), least);
            }
        };
        int last = 0, longest = 0, shortest = 1000;
        for (int vsync = 0; vsync <= hz; vsync++) {
            long nanos = 5_000_000_000L + (long) (vsync * 1e9 / hz);
            AnimationUtils.frame = nanos / 1000000L;
            int before = drawn[0];
            if (vsync == 0) {
                view.invalidate();
            } else {
                Choreographer.getInstance().frame(nanos);
            }
            if (drawn[0] > before && vsync > 0) {
                longest = Math.max(longest, vsync - last);
                shortest = Math.min(shortest, vsync - last);
                last = vsync;
            }
        }
        return (drawn[0] - 1) + " " + longest + " " + shortest;
    }
}
