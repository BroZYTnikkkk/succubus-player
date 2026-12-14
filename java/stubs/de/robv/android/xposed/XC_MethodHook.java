package de.robv.android.xposed;

import java.lang.reflect.Member;

/** Compile-time stand-in: both clients ship the real Xposed API (LSPlant), the plugins' hooks go through it. */
public abstract class XC_MethodHook {
    public XC_MethodHook() {
    }

    public XC_MethodHook(int priority) {
    }

    public void beforeHookedMethod(MethodHookParam param) throws Throwable {
    }

    public void afterHookedMethod(MethodHookParam param) throws Throwable {
    }

    public static final class MethodHookParam {
        public Member method;
        public Object thisObject;
        public Object[] args;

        public Object getResult() {
            return null;
        }

        public void setResult(Object result) {
        }
    }

    public class Unhook {
        public void unhook() {
        }
    }
}
