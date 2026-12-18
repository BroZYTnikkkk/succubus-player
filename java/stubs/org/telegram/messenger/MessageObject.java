// Compile-time stand-in for exteraGram 13.1.1's MessageObject, never packed into the DEX.
package org.telegram.messenger;

import org.telegram.tgnet.TLRPC;

public class MessageObject {
    public TLRPC.Message messageOwner;
    public float audioProgress;
    public int audioProgressMs;

    public double getDuration() {
        return 0;
    }

    public int audioProgressSec;

    public boolean isMusic() {
        return false;
    }

    public String getMusicTitle() {
        return null;
    }

    public String getMusicAuthor() {
        return null;
    }

    public int getId() {
        return 0;
    }

    public long getDialogId() {
        return 0;
    }

    public MessageObject(int account, TLRPC.Message message, boolean generateLayout, boolean checkMediaExists) {
    }
}
