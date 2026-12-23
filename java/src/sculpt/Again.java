// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.widget.Toast;

import org.telegram.messenger.Utilities;

import java.lang.reflect.Method;
import java.lang.reflect.Proxy;

/**
 * Restarts the plugin for the developer screen (P-233): the client turns it off and on again, as its own switch does.
 * In Java, because between the two there is no plugin whose Python could turn it on.
 */
public final class Again {
    private static final long UNLOADED = 400, NO_ANSWER = 8000;  // ms
    private static final Handler ui = new Handler(Looper.getMainLooper());

    private Again() {
    }

    /** done: said when the plugin is back. UI thread. */
    public static void restart(Context context, String id, String done) throws Exception {
        Object plugins = Class.forName("com.exteragram.messenger.plugins.PluginsController").getMethod("getInstance").invoke(null);
        Method enable = plugins.getClass().getMethod("setPluginEnabled", String.class, boolean.class, Utilities.Callback.class);
        Context app = context.getApplicationContext();
        boolean[] asked = {false};
        Runnable on = () -> {
            if (asked[0]) {
                return;
            }
            asked[0] = true;
            try {
                enable.invoke(plugins, id, true, answer(error -> ui.post(() ->
                        Toast.makeText(app, error == null ? done : error, Toast.LENGTH_LONG).show())));
            } catch (Throwable e) {
                Log.w("SculptPlayer", "restart, on: " + e);
                Toast.makeText(app, String.valueOf(e), Toast.LENGTH_LONG).show();
            }
        };
        ui.postDelayed(on, NO_ANSWER);  // whatever happens to the first half, the plugin comes back
        enable.invoke(plugins, id, false, answer(error -> ui.postDelayed(on, UNLOADED)));
    }

    /**
     * The client's callback, of a class that isn't the plugin's. The engine of .elyx plugins is Python, and Python keeps
     * Java classes by name: after one restart a class of ours is another class of the same name, and the engine refuses
     * it ("cannot create X proxy from X instance"), so the button would work once.
     */
    private static Object answer(Utilities.Callback<String> then) {
        return Proxy.newProxyInstance(Utilities.class.getClassLoader(), new Class<?>[]{Utilities.Callback.class}, (self, method, args) -> {
            switch (method.getName()) {
                case "run":
                    then.run(args[0] instanceof String ? (String) args[0] : null);  // no error: a bare Object
                    return null;
                case "equals":
                    return self == args[0];
                case "hashCode":
                    return System.identityHashCode(self);
                case "toString":
                    return "restart";
                default:
                    return null;
            }
        });
    }
}
