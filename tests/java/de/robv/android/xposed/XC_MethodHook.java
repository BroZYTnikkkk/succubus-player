package de.robv.android.xposed;

public abstract class XC_MethodHook {
    public XC_MethodHook(int priority) { }
    public void beforeHookedMethod(MethodHookParam param) { }
    public void afterHookedMethod(MethodHookParam param) { }

    public static final class MethodHookParam {
        public Object thisObject;
        public Object[] args;
        private Object result;
        public boolean set;

        public Object getResult() { return result; }
        public void setResult(Object value) { result = value; set = true; }
    }

    public class Unhook {
        public void unhook() { }
    }
}
