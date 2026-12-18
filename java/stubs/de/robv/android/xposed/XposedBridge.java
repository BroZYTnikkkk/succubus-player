package de.robv.android.xposed;

import java.lang.reflect.Member;

/** Compile-time stand-in (see XC_MethodHook). */
public final class XposedBridge {
    public static XC_MethodHook.Unhook hookMethod(Member method, XC_MethodHook callback) {
        return null;
    }

    public static void unhookMethod(Member method, XC_MethodHook callback) {
    }

    public static Object invokeOriginalMethod(Member method, Object self, Object[] args) throws Throwable {
        return null;
    }
}
