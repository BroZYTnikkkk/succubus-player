// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.view.View;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;

/**
 * The client's own queue in the player's sheet: the player shows its own one instead, and this one stays INVISIBLE. It
 * looked its songs' files up and painted its rows at every change of song and on every step of a change of colors all the
 * same (about 20 ms on the UI thread as a swiped cover lands, P-220). Not while it is not seen.
 */
public final class Unseen {
    private static final List<XC_MethodHook.Unhook> HOOKS = new ArrayList<>();

    private Unseen() {
    }

    /** "" when the hooks went in, else why not. */
    public static String install(Class<?> queue) {
        uninstall();
        try {
            for (Method method : queue.getDeclaredMethods()) {
                String name = method.getName();
                if (!name.equals("updateCells") && !name.equals("setColors")) {
                    continue;
                }
                HOOKS.add(XposedBridge.hookMethod(method, new XC_MethodHook() {
                    @Override
                    public void beforeHookedMethod(MethodHookParam param) {
                        if (((View) param.thisObject).getVisibility() != View.VISIBLE) {
                            param.setResult(null);
                        }
                    }
                }));
            }
            return HOOKS.isEmpty() ? "no methods" : "";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        for (XC_MethodHook.Unhook hook : HOOKS) {
            try {
                hook.unhook();
            } catch (Throwable ignored) {
            }
        }
        HOOKS.clear();
    }
}
