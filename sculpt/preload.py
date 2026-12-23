# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The next song's tags and cover, read ahead in the background.

MediaController.playMessage reads the new song's tags and cover (AudioInfoCache.get) on the main thread, and the
client reads ahead only its own neighbors, which in our queues are often not the song that comes next: the change of
songs then stood still for about 100 ms reading the file. The client's cache keeps three songs, the playing one and
its neighbors, so the next one is read a little before the end, and once more just before it, in case a neighbor
pushed it out in between. The songs a swipe leads to are read once the last change has settled, and again as the finger
lets go: the song then changes when its tags are there (hooks.SwipeHook)."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass

from .common import MEDIA_CONTROLLER, _log

LEAD = 25.0  # seconds before the end: the next song is read ahead
AGAIN = 12.0  # and once more this close to the end, before a crossfade starts
EVERY = 10.0  # the longest wait between two looks at the time left


class Reading(dynamic_proxy(jclass("java.lang.Runnable"))):
    """One read of some songs' tags on the client's background queue, where AudioInfoCache.preload posts its own work:
    the songs are asked for in the first run, and the second comes after them."""

    def __init__(self, cache, queue, songs):
        super().__init__()
        self.cache = cache
        self.queue = queue
        self.songs = songs
        self.done = False

    def run(self):
        songs, self.songs = self.songs, None
        if songs is None:
            self.done = True
            return
        try:
            for song in songs:
                self.cache.preload(song)
        except Exception as e:
            _log("preload: %s" % e)
        self.queue.postRunnable(self)


class NextInfo:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.done = None  # (song, next song, pass) last read ahead
        self.cache = None
        try:
            self.cache = jclass("com.exteragram.messenger.player.AudioInfoCache")
        except Exception as e:
            _log("preload: no AudioInfoCache (%s)" % type(e).__name__)

    def read(self, songs):
        """Reads these songs' tags in the background, but for those the client has: a Reading, done once they are there."""
        songs = [song for song in songs if song is not None]
        if self.cache is None or not songs:
            return None
        queue = jclass("org.telegram.messenger.Utilities").globalQueue
        reading = Reading(self.cache, queue, songs)
        queue.postRunnable(reading)
        return reading

    def song_started(self):
        if self.cache is None:
            return
        self.token += 1
        token = self.token
        run_on_ui_thread(lambda: self._check(token), 1500)

    def stop(self):
        self.token += 1

    def on_seek(self):
        """After a seek the time left is new: the look is posted again (the seek's own position settles first)."""
        if self.cache is None:
            return
        self.token += 1
        self._post(self.token, 0.5)

    def _post(self, token, seconds):
        run_on_ui_thread(lambda: self._check(token), int(max(0.3, seconds) * 1000))

    def _check(self, token):
        if token != self.token:
            return
        try:
            self._check_now(token)
        except Exception as e:
            _log("preload: %s" % e)

    def _check_now(self, token):
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        if controller.isMessagePaused():
            self._post(token, EVERY)  # a resume goes through playMessage too, but a seek while paused does not
            return
        duration = float(message.getDuration() or 0)
        if duration <= 0:
            return
        remaining = duration - float(message.audioProgressSec or 0)
        if remaining > LEAD:
            self._post(token, min(EVERY, remaining - LEAD))
            return
        from .transitions import next_song
        following = next_song(self.plugin, controller, message)
        if following is not None:
            step = 2 if remaining <= AGAIN + 1 else 1
            key = (message.getId(), following.getId(), step)
            if self.done != key:
                self.done = key
                self.cache.preload(following)  # posts the reading to the client's background queue
        if remaining > AGAIN + 1:
            self._post(token, remaining - AGAIN)
