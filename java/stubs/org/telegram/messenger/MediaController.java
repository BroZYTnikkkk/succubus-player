// Compile-time stand-in for exteraGram's MediaController (13.1.1 and 13.2.2 agree on these), never packed into a DEX.
package org.telegram.messenger;

public class MediaController {
    public static MediaController getInstance() {
        return null;
    }

    public MessageObject getPlayingMessageObject() {
        return null;
    }

    public long getProgressMs(MessageObject messageObject) {
        return 0;
    }

    public boolean isMessagePaused() {
        return false;
    }

    public float getPlaybackSpeed(boolean music) {
        return 1f;
    }

    public boolean seekToProgress(MessageObject messageObject, float progress) {
        return false;
    }

    public boolean playMessage(MessageObject messageObject) {
        return false;
    }

    public boolean pauseMessage(MessageObject messageObject) {
        return false;
    }

    public void playNextMessage() {
    }

    public void playPreviousMessage() {
    }
}
