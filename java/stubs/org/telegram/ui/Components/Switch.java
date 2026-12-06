// Compile-time stand-in for Telegram's Switch, never packed into the DEX.
package org.telegram.ui.Components;

import android.content.Context;
import android.view.View;
import org.telegram.ui.ActionBar.Theme;

public class Switch extends View {
    public Switch(Context context, Theme.ResourcesProvider resourcesProvider) {
        super(context);
    }
}
