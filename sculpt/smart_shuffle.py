# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Smart shuffle (P-126): the queue stays a shuffled queue, but on the go the few songs after the next one line up
behind each other, following what is playing (tempo, energy, another author, songs skipped before).

The next song is never moved. The WINDOW songs after it are ordered among themselves; a song moved back CAP places from
its random place in all stays where it is. Songs put on a place by hand (Play next, dragged) never move. A song without
a passport counts as an average one. Off by default: shuffle then is the client's own, nothing changed."""

from .i18n import tr

SMART_KEY = "smart_shuffle"
STRENGTH_KEY = "smart_strength"
WEAK, LIGHT, MEDIUM, STRONG = 0, 1, 2, 3
STRENGTHS = (WEAK, LIGHT, MEDIUM, STRONG)
WINDOW = 3  # the songs after the next one that line up
CAP = 3  # places a song may move back from its random place in all


def strength_names():
    return {WEAK: tr("Слабо"), LIGHT: tr("Легко"), MEDIUM: tr("Средне"), STRONG: tr("Сильно")}


def strength_descriptions():
    return {
        WEAK: tr("Почти обычное перемешивание, только самые неудачные соседи расходятся."),
        LIGHT: tr("Песни чуть подстраиваются друг под друга, порядок всё ещё случайный."),
        MEDIUM: tr("Заметно подстраивается под то, что играет."),
        STRONG: tr("Следующие песни выбираются по тому, что играет, случайность — меньше."),
    }


def on(plugin):
    return bool(plugin.get_setting(SMART_KEY, False))


def strength(plugin):
    try:
        value = int(plugin.get_setting(STRENGTH_KEY, LIGHT))
    except (TypeError, ValueError):
        return LIGHT
    return value if value in STRENGTHS else LIGHT


WEIGHT = {WEAK: 0.35, LIGHT: 0.7, MEDIUM: 1.4, STRONG: 3.0}  # how much the fit counts against the dice (0..1)
STAR = "M12 1L14.2 9.8L23 12L14.2 14.2L12 23L9.8 14.2L1 12L9.8 9.8Z"  # the mark on the shuffle button


def _key(message):
    return (message.getDialogId(), message.getId())


class SmartShuffle:
    """Lines up the songs after the next one when a song starts (plugin.song_settled), see the module's text."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.pinned = set()  # songs put on a place by hand: (dialog, id)
        self.pushes = {}  # (dialog, id) -> places moved back so far
        self.loose = False  # while set, songs put next are not pinned ("Shuffle, then:" in the selection)

    def pin(self, message):
        if message is not None and not self.loose:
            self.pinned.add(_key(message))

    def arrange(self):
        """The WINDOW songs after the next one, in a better order; the next one stays."""
        plugin = self.plugin
        if not on(plugin):
            return
        from java import jclass
        from .common import MEDIA_CONTROLLER, _log
        config = jclass("org.telegram.messenger.SharedConfig")
        if not config.shuffleMusic:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        mixed = plugin.media_fields.get(controller, "shuffledPlaylist")
        if playing is None or mixed is None:
            return
        at = mixed.indexOf(playing)
        # the list plays towards index 0: at - 1 is the next song, then at - 2, at - 3...
        slots = [i for i in range(at - 2, at - 2 - WINDOW, -1) if i >= 0]
        if at < 1 or len(slots) < 2:
            return
        songs = [mixed.get(i) for i in slots]
        free = [k for k, m in enumerate(songs) if _key(m) not in self.pinned and self.pushes.get(_key(m), 0) < CAP]
        if len(free) < 2:
            return
        weight = WEIGHT[strength(plugin)]
        rng = __import__("random").Random()
        left = [songs[k] for k in free]
        order = list(songs)
        before = mixed.get(at - 1)
        for k in range(len(songs)):
            if k not in free:
                before = songs[k]
                continue
            best = max(left, key=lambda m: weight * self.fit(before, m) + rng.random())
            left.remove(best)
            order[k] = best
            before = best
        if order == songs:
            return
        for k, message in enumerate(order):
            moved = k - songs.index(message)
            if moved > 0:
                self.pushes[_key(message)] = self.pushes.get(_key(message), 0) + moved
            mixed.set(slots[k], message)
        if len(self.pushes) > 4096:
            self.pushes.clear()
        _log("smart shuffle: %s" % " | ".join(self.name(m) for m in order))
        player = plugin.player
        if player is not None and player.queue_visible():
            player.queue_screen.refresh_soon()

    def fit(self, before, message):
        """How well message follows before: 0 (badly) .. about 1 (well)."""
        from .endless import _authors, tempo_near
        from .transitions import _file
        endless = self.plugin.endless
        a = endless._sound(_file(before)) if endless is not None else None
        b = endless._sound(_file(message)) if endless is not None else None
        if a is not None and b is not None:
            tempo = tempo_near(a.bpm, b.bpm) if a.bpm and b.bpm else 0.4
            energy = max(0.0, 1.0 - abs(a.energy - b.energy) / 0.3)
            score = 0.5 * tempo + 0.5 * energy
        else:
            score = 0.45  # no passport: an average song
        if _authors(self.author(before)) & _authors(self.author(message)):
            score -= 0.6  # the same author twice in a row
        skipped = endless._skip_book().get(_file(message) or "") if endless is not None else None
        if skipped:
            score -= 0.25 * min(skipped[0], 2)
        return score

    @staticmethod
    def author(message):
        try:
            return str(message.getMusicAuthor() or "")
        except Exception:
            return ""

    def name(self, message):
        try:
            return "%s - %s" % (self.author(message), message.getMusicTitle())
        except Exception:
            return "?"

    def order_buttons(self, sheet):
        """After MusicPlayerSheet.updateOrderButtons: a small star on the shuffle button while smart shuffle is on."""
        from java import jclass
        button = self.plugin.sheet_fields.get(sheet, "shuffleButton")
        if button is None:
            return
        drawable = button.getDrawable()
        Layer = jclass("android.graphics.drawable.LayerDrawable")
        mine = drawable is not None and drawable.getClass().getName() == "android.graphics.drawable.LayerDrawable" and \
            drawable.getNumberOfLayers() == 2
        want = on(self.plugin) and jclass("org.telegram.messenger.SharedConfig").shuffleMusic
        if want and not mine:
            star = self.star()
            if star is None or drawable is None:
                return
            from java import jarray
            both = Layer(jarray(jclass("android.graphics.drawable.Drawable"))([drawable, star]))
            from .common import _dp
            # the button draws its icon at its own size (ScaleType.CENTER): a margin round the icon makes room for the
            # star in the corner, off the arrows
            both.setLayerInset(0, _dp(7), _dp(7), _dp(7), _dp(7))
            both.setLayerInset(1, _dp(29), _dp(3), _dp(3), _dp(29))
            button.setImageDrawable(both)
        elif not want and mine:
            button.setImageDrawable(drawable.getDrawable(0))

    def star(self):
        from java import jclass, jint
        from .common import _dp, sculpt_method
        parse = sculpt_method("sculpt.SvgPath", "parse")
        if parse is None:
            return None
        shape = jclass("android.graphics.drawable.ShapeDrawable")(
            jclass("android.graphics.drawable.shapes.PathShape")(parse.invoke(None, STAR), 24.0, 24.0))
        paint = shape.getPaint()
        paint.setAntiAlias(True)
        paint.setColor(jint(-16777216))
        shape.setIntrinsicWidth(_dp(6))
        shape.setIntrinsicHeight(_dp(6))
        return shape
