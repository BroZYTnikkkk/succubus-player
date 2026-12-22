package android.os;

import java.util.HashMap;
import java.util.Map;

public class Handler {
    public interface Callback { boolean handleMessage(Message message); }

    private static final HashMap<Runnable, Long> LATER = new HashMap<>();

    public static void later(Runnable run, long ms) { LATER.put(run, ms); }
    public static void forget(Runnable run) { LATER.remove(run); }

    /** The test's clock went on. */
    public static void tick(long ms) {
        for (Map.Entry<Runnable, Long> each : new HashMap<>(LATER).entrySet()) {
            if (each.getValue() <= ms) {
                LATER.remove(each.getKey());
                each.getKey().run();
            } else {
                LATER.put(each.getKey(), each.getValue() - ms);
            }
        }
    }
}
