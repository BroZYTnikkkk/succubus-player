# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Downloads that wait for their service's session check (BroNik 2026-12-24): "!" over the tab of Downloads
(Player.update_badge) and a message at the bottom edge whose button opens the check at once, with no way through
Downloads. The queue and the check itself belong to the module mornye_search (plugin.extensions)."""

import time

from . import notices
from .common import _log
from .i18n import tr

KEPT = "checks_waiting"  # the services, by commas: after a restart the queue is made only once Downloads are needed
MESSAGE_MS = 9000  # long enough to read it and to reach the button


def service_name(extensions, service):
    manager = getattr(extensions, "manager", None)
    return getattr(manager.manifest(service) if manager is not None else None, "display_name", None) or service


class CheckWatch:
    def __init__(self, plugin):
        self.plugin = plugin
        self.source = None  # the Extensions listened to
        self.queue = None
        self.since = 0.0
        self.seen = set()  # ids of the waiting downloads already known
        self.told = set()  # services named since the queue last came to rest: an album asks once, not song by song
        self.kept = str(plugin.get_setting(KEPT, "") or "")

    def attach(self):
        """A listener of ModuleHost: the module came, went or was made anew."""
        extensions = getattr(self.plugin, "extensions", None)
        if extensions is self.source:
            return
        self.detach()
        self.source = extensions
        if extensions is not None:
            self.since = time.time()
            extensions.listeners.append(self.changed)

    def detach(self):
        source, self.source, self.queue = self.source, None, None
        if source is not None and self.changed in source.listeners:
            source.listeners.remove(self.changed)

    def waiting(self):
        """The queue's items that wait for a check; None before the queue is made."""
        queue = getattr(self.source, "queue", None)
        if queue is None:
            return None
        with queue.lock:
            return [item for item in queue.items if item.get("status") == "failed"
                    and item.get("error_type") == "verification_required" and item.get("service")]

    def needed(self):
        """Whether a download waits for a check. Cheap enough for the UI thread."""
        if self.source is None:
            return False
        items = self.waiting()
        return bool(self.kept if items is None else items)

    def changed(self):
        """A download moved (on the UI thread, at most 4 times a second)."""
        items = self.waiting()
        if items is None:
            return
        if self.source.queue is not self.queue:
            self.queue = self.source.queue
            self.seen = {item["id"] for item in items if (item.get("added") or 0) < self.since}  # from before the restart
        fresh = [item for item in items if item["id"] not in self.seen]
        self.seen = {item["id"] for item in items}
        kept = ",".join(sorted({item["service"] for item in items}))
        if kept != self.kept:
            self.kept = kept
            self.plugin.set_setting(KEPT, kept)
        for service in dict.fromkeys(item["service"] for item in fresh):
            if service not in self.told:
                self.told.add(service)
                self.tell(service, [item.get("title") or tr("песню") for item in fresh if item["service"] == service])
        if not self.source.active_count():
            self.told.clear()

    def in_downloads(self):
        """The open Downloads screen says it itself, with the same button."""
        player = self.plugin.player
        for _, stack in player.stacks() if player is not None else ():
            if stack is not None and stack.visible and stack.stack and hasattr(stack.stack[-1], "needs_check"):
                return True
        return False

    def tell(self, service, titles):
        if self.in_downloads():
            return
        name = service_name(self.source, service)
        if len(titles) == 1:
            text = tr("«%s» просит пройти проверку, чтобы отдать «%s».") % (name, titles[0])
        else:
            text = tr("«%s» просит пройти проверку. Ждут песни: %d.") % (name, len(titles))
        notices.show_notice(self.plugin, text, action_label=tr("Проверить"), action=lambda: self.check(service),
                            duration_ms=MESSAGE_MS)

    def say(self, text):
        notices.show_notice(self.plugin, text)

    def check(self, service):
        extensions = self.source
        if extensions is None:
            return
        extensions.verify_service(service, self.say, lambda: self.again(service))

    def again(self, service):
        """The check is passed: every song that waited for this service is downloaded now."""
        extensions = self.source
        ids = [item["id"] for item in self.waiting() or () if item["service"] == service]
        if not ids:
            return

        def task(_):
            queue = extensions.downloads()
            for item_id in ids:
                queue.retry(item_id)

        extensions.work(task, None, lambda text: _log("after the check: %s" % text))
