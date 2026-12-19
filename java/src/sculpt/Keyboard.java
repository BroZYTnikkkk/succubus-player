// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.app.Activity;
import android.content.Context;
import android.util.Log;
import android.view.View;
import android.view.inputmethod.InputMethodManager;

import java.lang.reflect.Method;

/** Puts the keyboard away when the player or the popup is touched (BroNik 2026-12-19). */
public final class Keyboard {
    private static Method tall;
    private static boolean broken;

    private Keyboard() {
    }

    /** Telegram's own. False: its window is not the one in front. */
    public static boolean hide() {
        try {
            Object activity = Class.forName("org.telegram.ui.LaunchActivity").getField("instance").get(null);
            View decor = activity == null ? null : ((Activity) activity).getWindow().getDecorView();
            if (decor == null || !decor.hasWindowFocus()) {
                return false;
            }
            hide(decor);
            return true;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "keyboard: " + e);
            return false;
        }
    }

    static void hide(View any) {
        try {
            manager(any).hideSoftInputFromWindow(any.getWindowToken(), 0);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "keyboard: " + e);
        }
    }

    private static InputMethodManager manager(View any) {
        return (InputMethodManager) any.getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
    }

    /** Whether a keyboard stands on the screen, whoever asked for it. */
    static boolean shown(View any) {
        if (broken) {
            return false;
        }
        try {
            if (tall == null) {
                tall = InputMethodManager.class.getMethod("getInputMethodWindowVisibleHeight");
            }
            return (Integer) tall.invoke(manager(any)) > 0;
        } catch (Throwable e) {
            broken = true;  // another app's keyboard stays then
            Log.w("SculptPlayer", "keyboard: " + e);
            return false;
        }
    }
}
