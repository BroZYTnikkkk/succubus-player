// Compile-time stand-in for exteraGram's BackupImageView, never packed into the DEX.
package org.telegram.ui.Components;

import android.content.Context;
import android.view.View;

import org.telegram.messenger.ImageReceiver;

public class BackupImageView extends View {
    public BackupImageView(Context context) {
        super(context);
    }

    public void setRoundRadius(int value) {
    }

    public ImageReceiver getImageReceiver() {
        return null;
    }
}
