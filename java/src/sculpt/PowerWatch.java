// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;
import android.os.Build;
import android.os.PowerManager;

/**
 * Watches Android's battery level, charging state and system power saver with one BroadcastReceiver, so Python
 * never polls the battery on draw frames. Static state only: Python cannot hold objects of this DEX across a
 * reinstall.
 */
public final class PowerWatch {

    private static BroadcastReceiver receiver;
    private static Runnable onChange;
    private static volatile int percent = -1;
    private static volatile boolean charging;
    private static volatile boolean systemSave;

    private PowerWatch() {
    }

    /** Registers the receiver on the application context and reads the sticky battery state right away. */
    public static void start(Context context, Runnable callback) {
        if (context == null) {
            return;
        }
        Context app = context.getApplicationContext();
        if (app == null) {
            app = context;
        }
        stop(app);
        onChange = callback;
        IntentFilter filter = new IntentFilter();
        filter.addAction(Intent.ACTION_BATTERY_CHANGED);
        filter.addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED);
        BroadcastReceiver rx = new BroadcastReceiver() {
            @Override
            public void onReceive(Context ctx, Intent intent) {
                if (read(ctx, intent)) {
                    Runnable run = onChange;
                    if (run != null) {
                        run.run();
                    }
                }
            }
        };
        Intent sticky;
        if (Build.VERSION.SDK_INT >= 33) {
            sticky = app.registerReceiver(rx, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            sticky = app.registerReceiver(rx, filter);
        }
        receiver = rx;
        read(app, sticky);
    }

    public static void stop(Context context) {
        onChange = null;
        BroadcastReceiver rx = receiver;
        receiver = null;
        if (rx != null && context != null) {
            Context app = context.getApplicationContext();
            try {
                (app != null ? app : context).unregisterReceiver(rx);
            } catch (Throwable ignored) {
            }
        }
    }

    public static int percent() {
        return percent;
    }

    public static boolean charging() {
        return charging;
    }

    public static boolean systemSave() {
        return systemSave;
    }

    private static boolean read(Context context, Intent intent) {
        int nextPercent = percent;
        boolean nextCharging = charging;
        boolean nextSave = systemSave;
        if (intent != null && (Intent.ACTION_BATTERY_CHANGED.equals(intent.getAction())
                || intent.hasExtra(BatteryManager.EXTRA_LEVEL))) {
            int level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            if (level >= 0 && scale > 0) {
                nextPercent = Math.max(0, Math.min(100, Math.round(level * 100f / scale)));
            }
            int status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
            int plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0);
            nextCharging = plugged != 0
                    || status == BatteryManager.BATTERY_STATUS_CHARGING
                    || status == BatteryManager.BATTERY_STATUS_FULL;
        }
        try {
            PowerManager pm = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
            if (pm != null) {
                nextSave = pm.isPowerSaveMode();
            }
        } catch (Throwable ignored) {
        }
        boolean changed = nextPercent != percent || nextCharging != charging || nextSave != systemSave;
        percent = nextPercent;
        charging = nextCharging;
        systemSave = nextSave;
        return changed;
    }
}
