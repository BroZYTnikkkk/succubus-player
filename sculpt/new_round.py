# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""A mixed queue that came to its end is mixed again, so the next round plays in a new order (setting "reshuffle").

MediaController walks shuffledPlaylist towards index 0 and then starts from its other end with the very same order.
The new order is made while the last song still plays: the crossfade, the swipe and "next" all name the same song.
The endless playlist has no end, so it is left alone.
"""

import random

from java import jclass

from .common import MEDIA_CONTROLLER, _log

SETTING_KEY = "reshuffle"


class NewRound:
    def __init__(self, plugin):
        self.plugin = plugin
        self.key = None  # the list self.others was made for
        self.others = None  # every song but the last one, mixed; the first to play stands at the end
        self.step = None  # what after() has to finish: "on" (the round plays on), "stop" (the music stopped)

    def coming(self, controller, message):
        """The next round's songs while message, the last one of this round, plays; None when nothing is mixed."""
        if message is None or not self.plugin.get_setting(SETTING_KEY, True):
            return None
        config = jclass("org.telegram.messenger.SharedConfig")
        if not config.shuffleMusic:
            return None
        endless = self.plugin.endless
        if config.repeatMode == 0 and endless is not None and endless.on():
            return None
        mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
        if mixed is None or mixed.size() < 2 or mixed.indexOf(message) != 0:
            return None
        key = (mixed.size(), mixed.hashCode())
        if key != self.key:
            others = jclass("java.util.ArrayList")(mixed.subList(1, mixed.size()))
            jclass("java.util.Collections").shuffle(others)
            self.key, self.others = key, others
        return self.others

    def first(self, controller, message):
        """The song the next round starts with, or None."""
        others = self.coming(controller, message)
        return others.get(others.size() - 1) if others is not None else None

    def before(self, by_stop):
        """Before MediaController.playNextMessageWithoutOrder."""
        self.step = None
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        others = self.coming(controller, message)
        if others is None:
            return
        loops = self.plugin.media_fields.field("forceLoopCurrentPlaylist").getBoolean(controller)
        mode = jclass("org.telegram.messenger.SharedConfig").repeatMode
        if by_stop and not loops:
            if mode == 2:
                return  # the same song again
            if mode == 0:
                self.step = "stop"
                return
        # the last song keeps index 0, so the step down from it still goes round to the other end
        self.put(controller, [message], others)
        self.step = "on"

    def after(self):
        """After it: the song that closed the last round gets a place of its own in the new one."""
        step, self.step = self.step, None
        if step is None:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
        if step == "stop":
            others = self.coming(controller, message)
            if others is None:
                return
            self.put(controller, others, [message])  # "play" starts the new round from the song on the screen
        else:
            # not second: the crossfade into that one is planned already
            place = random.randint(0, max(0, mixed.size() - 3))
            jclass("java.util.Collections").rotate(mixed.subList(0, place + 1), -1)
        self.key = self.others = None
        index = mixed.indexOf(message)
        if index >= 0:
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)
        _log("new round: %d songs mixed again (%s)" % (mixed.size(), step))
        queues = self.plugin.queues
        if queues is not None:
            queues.snapshot()
            queues.save()
        player = self.plugin.player
        if player is not None and player.queue_visible():
            player.queue_screen.refresh_soon()

    def put(self, controller, *parts):
        songs = jclass("java.util.ArrayList")()
        for part in parts:
            if isinstance(part, list):
                for message in part:
                    songs.add(message)
            else:
                songs.addAll(part)
        mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
        mixed.clear()
        mixed.addAll(songs)
