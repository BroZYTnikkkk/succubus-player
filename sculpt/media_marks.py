# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The client's marks that bring the music back by itself.

MediaController remembers that a song was playing when a video or a sound took over: wasPlayingAudioBeforePause
(set when another player starts with sound, or the audio focus goes for a while) and resumeAudioOnFocusGain (the
focus). The photo viewer's close (tryResumePausedAudio) and the focus coming back play the song again. The client
clears a mark only there, so an old one played music the listener had paused since: a photo opened and closed, a
video in a chat started the song. A pause or a play by the listener clears both marks; a pause the media made itself
(MediaController.didReceivedNotification, onAudioFocusChange on the stack) keeps them, so the music still comes back
after a video that stopped it."""

from java import jclass

from .common import _log

MARKS = ("wasPlayingAudioBeforePause", "resumeAudioOnFocusGain")
BY_MEDIA = ("didReceivedNotification", "onAudioFocusChange")  # onAudioFocusChange's lambda carries the name too


class MediaMarks:
    def __init__(self, plugin):
        self.plugin = plugin
        self.fields = None
        fields = plugin.media_fields
        try:
            for name in MARKS:
                fields.field(name)
            self.fields = fields
        except Exception as e:
            _log("media marks: %s" % type(e).__name__)  # an old mark may then play a paused song, as in the client

    @staticmethod
    def _by_media():
        """The pause comes from the client's own reaction to a video or to the audio focus."""
        controller_name = "org.telegram.messenger.MediaController"
        for frame in jclass("java.lang.Thread").currentThread().getStackTrace():
            if str(frame.getClassName()).startswith(controller_name):
                method = str(frame.getMethodName())
                for name in BY_MEDIA:
                    if name in method:
                        return True
        return False

    def clear(self, controller):
        for name in MARKS:
            self.fields.field(name).setBoolean(controller, False)

    def paused(self, controller):
        """After MediaController.pauseMessage."""
        if self.fields is None or self._by_media():
            return
        self.clear(controller)

    def resumed(self, controller):
        """After MediaController.resumeAudio: the song plays again, an old mark has nothing left to bring back."""
        if self.fields is None:
            return
        self.clear(controller)
