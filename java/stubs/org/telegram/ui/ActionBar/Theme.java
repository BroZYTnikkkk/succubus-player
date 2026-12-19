// Compile-time stand-in for Telegram's Theme, never packed into the DEX.
package org.telegram.ui.ActionBar;

public class Theme {
    public static int key_windowBackgroundWhite;
    public static int key_featuredStickers_addButton;
    public static int key_chats_actionIcon;
    public static int key_windowBackgroundWhiteBlackText;

    public interface ResourcesProvider {
        int getColor(int key);
    }

    public static int getColor(int key) {
        return 0;
    }

    public static boolean isCurrentThemeDark() {
        return false;
    }
}
