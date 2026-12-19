// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.util.Log;
import android.view.View;
import android.view.ViewGroup;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Set;
import java.util.WeakHashMap;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

/**
 * Telegram's bar with the song over the chats (FragmentContextView) while the popup player is on: its checkPlayer sees
 * no song then and hides the bar by itself, with its own animation and with a call or a location in its place. Voice
 * messages keep it: the popup does not show them. The chat list's own bar goes away the same way for the floating
 * button (Fab). Everything runs on the UI thread, where the bar reads the song.
 */
public final class ChatBar {
    private static final Set<View> BARS = Collections.newSetFromMap(new WeakHashMap<View, Boolean>());
    private static XC_MethodHook.Unhook hook;
    private static Method check;
    private static Field playing, location;
    private static boolean hidden;
    private static MessageObject held;
    private static int depth;

    private ChatBar() {
    }

    /** "" when the hook went in, else why not. */
    public static String install(Class<?> bar) {
        uninstall();
        try {
            playing = MediaController.class.getDeclaredField("playingMessageObject");
            playing.setAccessible(true);
            location = bar.getDeclaredField("isLocation");
            location.setAccessible(true);
            check = bar.getDeclaredMethod("checkPlayer", boolean.class);
            check.setAccessible(true);
            hook = XposedBridge.hookMethod(check, new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    BARS.add((View) param.thisObject);
                    if (depth++ == 0 && (hidden || Fab.covers(param.thisObject))) {
                        take();
                    }
                }

                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    if (--depth <= 0) {
                        depth = 0;
                        giveBack();
                        Fab.changed();
                    }
                }
            });
            return hook != null ? "" : "no hook";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        show(true, null);
        if (hook != null) {
            try {
                hook.unhook();
            } catch (Throwable ignored) {
            }
            hook = null;
        }
        BARS.clear();
    }

    /** The popup is here (false) or gone (true): the bars on the screen look again; the others do when they come.
     *  root: Telegram's window, for the bars made before the hook. */
    public static void show(boolean shown, View root) {
        if (hidden == !shown || hook == null) {
            return;
        }
        hidden = !shown;
        refresh(root);
    }

    /** The popup stands in for the bar and for the button now. */
    static boolean away() {
        return hidden;
    }

    /** The playing song, also while a bar is kept from seeing it. */
    static MessageObject song() {
        return held != null ? held : MediaController.getInstance().getPlayingMessageObject();
    }

    /** The bars on the screen look for the song again. */
    public static void refresh(View root) {
        if (hook == null) {
            return;
        }
        if (root != null) {
            find(root);
        }
        for (View bar : new ArrayList<>(BARS)) {
            if (bar != null && bar.isAttachedToWindow()) {
                try {
                    check.invoke(bar, false);
                } catch (Throwable e) {
                    Log.w("SculptPlayer", "chat bar: " + e);
                }
            }
        }
        Fab.changed();
    }

    private static void find(View view) {
        if (check.getDeclaringClass().isInstance(view)) {
            try {
                if (!location.getBoolean(view)) {  // a chat has a second bar, for shared places: never a song's
                    BARS.add(view);
                }
            } catch (Throwable ignored) {
            }
        } else if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = group.getChildCount() - 1; i >= 0; i--) {
                if (group.getChildAt(i) != null) {
                    find(group.getChildAt(i));
                }
            }
        }
    }

    private static void take() {
        try {
            MediaController controller = MediaController.getInstance();
            MessageObject song = (MessageObject) playing.get(controller);
            if (song != null && song.isMusic()) {
                held = song;
                playing.set(controller, null);
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat bar: " + e);
        }
    }

    private static void giveBack() {
        MessageObject song = held;
        if (song == null) {
            return;
        }
        held = null;
        try {
            MediaController controller = MediaController.getInstance();
            if (playing.get(controller) == null) {
                playing.set(controller, song);
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat bar: " + e);
        }
    }
}
