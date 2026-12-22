package android.util;

public class Log {
    public static int w(String tag, String text) { sculpt.Rig.note("log " + text); return 0; }

    public static int w(String tag, String text, Throwable e) {
        java.io.StringWriter out = new java.io.StringWriter();
        e.printStackTrace(new java.io.PrintWriter(out));
        sculpt.Rig.note("log " + text + " " + out.toString().replace("\n", " | ").replace("\r", ""));
        return 0;
    }
}
