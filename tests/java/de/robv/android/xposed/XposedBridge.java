package de.robv.android.xposed;

import java.lang.reflect.Member;
import java.util.HashMap;

public final class XposedBridge {
    public static final HashMap<String, XC_MethodHook> HOOKS = new HashMap<>();

    public static XC_MethodHook.Unhook hookMethod(Member method, XC_MethodHook callback) {
        HOOKS.put(method.getDeclaringClass().getSimpleName() + "." + method.getName(), callback);
        return callback.new Unhook();
    }
}
