// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.widget.Toast;

import org.telegram.messenger.Utilities;

import java.lang.reflect.Method;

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
                enable.invoke(plugins, id, true, (Utilities.Callback<String>) error -> ui.post(() ->
                        Toast.makeText(app, error == null ? done : error, Toast.LENGTH_LONG).show()));
            } catch (Throwable e) {
                Log.w("SculptPlayer", "restart, on: " + e);
                Toast.makeText(app, String.valueOf(e), Toast.LENGTH_LONG).show();
            }
        };
        ui.postDelayed(on, NO_ANSWER);  // whatever happens to the first half, the plugin comes back
        enable.invoke(plugins, id, false, (Utilities.Callback<String>) error -> ui.postDelayed(on, UNLOADED));
    }
}
