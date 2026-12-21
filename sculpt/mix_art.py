# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The pictures on the Home tab's mix cards (BroNik 2026-12-09), one for each kind of mix (mixes.py):

    genre   a tilted grid of the mix's bare covers, the genre's name large over it
    year    the same, the year large
    decade  the decade's number very large, one big cover leaning in front of it
    radio   "X and similar": three authors' covers in circles, overlapping
    artist  one author: the author's cover over the card, the name on a slanted band of its color
    deep    "not heard for long": three leaning covers, faded, a little color left
    loved   a heart made of three favourite covers
    fresh   "not heard yet": one cover, sealed, with a NEW mark
    other   three covers fanned like cards in a hand
    playlist  a card of the Playlists tab (shape w x h): its covers in a tilted grid on the right half, three
            rows of two in sight, melting into the cover's color under the name on the left (BroNik: option B4)

The picture is drawn off the UI thread into one bitmap (covers, frames, grid, bands, washes) and kept for the
day: a card is one ImageView and its few texts, not twenty cover views (opening the player on Home froze for a
third of a second with views, measured 2026-12-09). The texts stay real TextViews over it. The card's color is
a real pixel of the first cover (BroNik: colors only from the cover's own pixels)."""

import colorsys
import collections
import datetime
import hashlib
import math
import os
import threading
import time

from android_utils import run_on_ui_thread
from java import jarray, jclass, jint

from .common import _dp
from .i18n import tr

BLACK = -16777216
WHITE = -1
BORDER = 3  # dp of the card's color around a framed cover

_colors = {}  # jpeg path -> a pixel's color
_lock = threading.Lock()
_pictures = collections.OrderedDict()  # a mix's picture key -> (Bitmap, color or None), the latest few
PICTURES_KEPT = 32
HEROES_KEPT = 2
SPARE = 0.1  # share of a grid's cells that may show a cover again (BroNik 2026-12-11: covers must not repeat)
TURN = -14.0  # degrees the grids are turned
ART_VERSION = 2  # raised when the pictures are drawn another way: the ones kept on disk are not taken
SAVED_DAYS = 2  # a picture kept on disk is for its day (the key has the date); older files are deleted
_saved = {}  # key's hash -> (file, color or None): the pictures on disk, so a restarted Telegram shows them at once
_saved_folder = [None]
_queue = []  # pictures waiting for the drawing thread: (key, job)
_queue_lock = threading.Lock()
_worker = [None]


def cover_color(jpg):
    """A pixel of the cover that stands for its color: from the hue most of the picture has (weighed by how vivid
    it is), the pixel closest to that hue's mean; the middle pixel by lightness for a gray cover. Off the UI thread."""
    with _lock:
        if jpg in _colors:
            return _colors[jpg]
    Factory = jclass("android.graphics.BitmapFactory")
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inSampleSize = 8
    bitmap = Factory.decodeFile(jpg, options)
    if bitmap is None:
        return None
    side = 16
    small = jclass("android.graphics.Bitmap").createScaledBitmap(bitmap, side, side, True)
    pixels = jarray(jint)(side * side)
    small.getPixels(pixels, 0, side, 0, 0, side, side)
    if small is not bitmap:
        small.recycle()
    bitmap.recycle()
    bins = {}
    plain = []
    for color in pixels:
        r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        plain.append((v, color))
        if s < 0.18 or v < 0.16:
            continue
        entry = bins.setdefault(int(h * 12) % 12, [0.0, 0.0, 0.0, 0.0, []])
        weight = s * v
        entry[0] += weight
        entry[1] += r * weight
        entry[2] += g * weight
        entry[3] += b * weight
        entry[4].append(color)
    if bins and max(e[0] for e in bins.values()) > side * side * 0.04:
        best = max(bins.values(), key=lambda e: e[0])
        mean = (best[1] / best[0], best[2] / best[0], best[3] / best[0])
        found = min(best[4], key=lambda c: sum((((c >> s) & 255) - m) ** 2 for s, m in zip((16, 8, 0), mean)))
    else:
        plain.sort()
        found = plain[len(plain) // 2][1]
    found = int(found) | BLACK
    if found > 0x7FFFFFFF:
        found -= 0x100000000
    with _lock:
        if len(_colors) >= 512:
            _colors.pop(next(iter(_colors)), None)
        _colors[jpg] = found
    return found


def _blend(a, b, amount):
    return jclass("androidx.core.graphics.ColorUtils").blendARGB(a, b, float(amount))


def _alpha(color, alpha):
    return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(color, alpha)


def _gray(color):
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    y = int(0.3 * r + 0.59 * g + 0.11 * b)
    return _blend(color, BLACK | (y << 16) | (y << 8) | y, 0.5)


def pick_covers(tracks, most, by_artist=False):
    """Paths of songs with different albums (or authors), in the mix's order."""
    from .music import split_artists
    paths, seen = [], set()
    for track in tracks:
        if "chat" in track:
            continue  # a song from Telegram has no file here to take a cover from
        if by_artist:
            names = split_artists(track.get("artist") or "")
            key = (names[0] if names else "").casefold()
        else:
            key = (track.get("album") or track["path"]).casefold()
        if key in seen:
            continue
        seen.add(key)
        paths.append(track["path"])
        if len(paths) == most:
            break
    return paths


class MixArt:
    """Draws one mix into a card's square (a FrameLayout of size x size dp), or into a mix screen's top (hero).

    Drawing a mix records what the picture is made of (self.ops) and adds the texts; a thread turns the record
    into one bitmap, which is kept, and the texts take their colors from the same cover."""

    def __init__(self, owner, square, size, radius, hero=None, shape=None):
        self.owner = owner
        self.shape = shape  # (width, height) dp of a card that is not square (a playlist's)
        self.hero = hero  # (width, height) dp: the picture over a whole mix screen's top, with more covers in it
        self.bare = False  # no small texts (the hero's: the screen names the mix itself)
        self.context = owner.context
        self.square = square
        self.size = size
        self.radius = radius
        self.mix = None
        self.texts = []  # (TextView, tone)
        self.ops = []
        self.xform = None  # (center x, center y, scale) dp: the hero's card picture, made large
        self.image = None
        self.faded = False
        self.banded = False
        self.color = None
        self.listener = None  # told the cover's color once it is found (the mix screen's header)

    # -- pieces: recorded, drawn by render()

    def cover(self, path, side, x, y, rotation=0.0, round_=False, framed=True, radius=None):
        self.ops.append((self.xform, "cover", path, side, x, y, float(rotation), round_, framed, radius))

    def grid(self, paths, width=None, height=None, cell=54):  # cells grown a step (BroNik 2026-12-09)
        """The covers in rows, turned a little and wider than the place, so it is cut at the edges. Each row is
        pushed sideways by its own amount (BroNik: a small shift). The cells grow until the ones in sight are
        no more than the different covers (SPARE aside), down to one cover over the whole place (BroNik
        2026-12-11: a cover must not show twice)."""
        self.ops.append((self.xform, "grid", list(paths), width or self.size, height or self.size, cell,
                         width is None and height is None))

    def fade(self, top, height):
        """A soft wash of the card's color under a text on bare covers: strongest at the card's edge."""
        self.ops.append((self.xform, "fade", top, height))

    def veil(self, alpha=158):
        self.ops.append((self.xform, "veil", alpha))

    def text(self, value, sp, x, y=None, bottom=None, bold=True, tone="light", width=None, lines=1, right=None,
             shadow=False):
        view = jclass("android.widget.TextView")(self.context)
        if shadow:  # over bare covers: a soft shade keeps it readable
            view.setShadowLayer(float(_dp(6)), 0.0, float(_dp(1)), 0xB0000000 - 0x100000000)
        view.setText(value)
        view.setTextSize(2, float(sp))
        view.setIncludeFontPadding(False)
        view.setMaxLines(lines)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        if lines > 1:
            view.setLineSpacing(0.0, 0.92)
        else:
            view.setSingleLine(True)
        if bold:
            view.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        place = Params(_dp(width) if width else -2, -2)
        if right is not None:
            place.gravity = 0x35  # top | right
            place.rightMargin = _dp(right)
            place.topMargin = _dp(y or 0)
        elif bottom is not None:
            place.gravity = 0x53  # bottom | left
            place.leftMargin = _dp(x)
            place.bottomMargin = _dp(bottom)
        else:
            place.leftMargin = _dp(x)
            place.topMargin = _dp(y or 0)
        self.square.addView(view, place)
        self.texts.append((view, tone))
        return view

    def name(self, value, room=56):
        """The mix's name at the bottom, clear of the play button."""
        if self.bare:
            return None
        return self.text(value, 14, 10, bottom=9, width=self.size - 10 - room, lines=2)

    # -- the kinds

    def draw(self, mix):
        self.square.removeAllViews()
        self.mix = mix
        self.texts, self.ops = [], []
        self.xform = None
        self.faded = False
        self.banded = False
        self.image = jclass("android.widget.ImageView")(self.context)
        self.image.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_XY)
        self.square.addView(self.image, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        if self.hero is not None:
            self.draw_hero(mix)
        else:
            self.compose(mix)
        self.paint(None)
        self.request()

    def draw_hero(self, mix):
        """The card's picture made large for the top of the mix's screen, with more covers: the grids fill it,
        the author's cover fills it, and the other pictures stand large over a dim grid of the mix's covers."""
        width, height = self.hero
        tracks = mix["tracks"]
        kind = mix.get("kind")
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        if kind == "playlist":  # its covers large and in even rows, as on its card (BroNik); the screen names it
            cell = 140
            step = cell + 6
            columns = int(width * 1.3 / step) + 2
            rows = int(height * 1.3 / step) + 2
            self.ops.append((self.xform, "block", pick_covers(tracks, 30), columns, rows, cell, width / 2.0,
                             height / 2.0))
            self.fade(True, 120)
            return
        if kind in ("genre", "year"):
            self.grid(pick_covers(tracks, 30), width, height, cell=86)
            self.fade(True, 120)
            big = mix["title"].upper() if kind == "genre" else (mix.get("key") or mix["title"])
            self.text(big, 40 if len(big) > 9 else 56, 20, y=18, width=width - 40, lines=2, tone="white", shadow=True)
            return
        if kind == "artist":
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, width, 0, (height - width) // 2, framed=False, radius=0)
            return
        self.grid(pick_covers(tracks, 30), width, height, cell=76)
        self.veil(205)
        # the card's own picture, large in the middle; its texts (a decade's number, NEW) in a frame made as large
        side = self.size
        scale = float(height - 40) / side
        inner = Frame(self.context)
        place = Params(_dp(side), _dp(side))
        place.leftMargin = _dp((width - side) // 2)
        place.topMargin = _dp((height - side) // 2)
        inner.setScaleX(scale)
        inner.setScaleY(scale)
        self.square.addView(inner, place)
        outer, self.square = self.square, inner
        self.xform = (width / 2.0, height / 2.0, scale)
        self.bare = True
        try:
            self.compose(mix)
        finally:
            self.square = outer
            self.bare = False
            self.xform = None

    def compose(self, mix):
        tracks = mix["tracks"]
        kind = mix.get("kind")
        size = self.size
        if kind == "playlist":
            width, height = self.shape
            # big cells: two rows in sight (BroNik), from about the middle to past the right edge; one more
            # column and two more rows are drawn so the turned grid still covers the corners
            cell = int(height / 2.0) - 6
            step = cell + 6
            left = width * 0.44
            self.ops.append((self.xform, "block", pick_covers(tracks, 20), 3, 4, cell,
                             left + (3 * step - 6) / 2.0, height / 2.0, True))
            self.ops.append((self.xform, "side", width * 0.44, width * 0.80))
            self.text(mix["title"], 16, 12, y=12, width=int(width * 0.58) - 12, lines=3, shadow=True)
            self.text(mix["subtitle"], 11, 12, bottom=10, width=int(width * 0.5), lines=2, bold=False, tone="soft",
                      shadow=True)
            return
        if kind in ("genre", "year"):
            self.grid(pick_covers(tracks, 20))  # the covers bare (BroNik: no color over them)
            big = mix["title"] if kind == "genre" else mix.get("key") or mix["title"]
            big = big.upper() if kind == "genre" else big
            long_ = len(big) > 7
            self.fade(True, 84 if long_ else 64)  # readable scrim under titles over bright covers
            self.fade(False, 64)
            self.text(big, 26 if long_ else 34, 10, y=9, width=size - 20, lines=2 if long_ else 1, tone="white",
                      shadow=True)
            if self.bare:
                pass
            elif kind == "genre":  # the authors: one quiet line, the genre's name says the rest
                self.text(mix["subtitle"], 11, 10, bottom=12, width=size - 10 - 52, bold=False, tone="white",
                          shadow=True)
            else:
                import datetime
                this_year = str(datetime.date.today().year) == str(mix.get("key"))
                self.text(tr("Новое за год") if this_year else tr("Песни года"), 14, 10, bottom=9, width=size - 66,
                          tone="white", shadow=True)
        elif kind == "decade":
            key = mix.get("key") or ""
            number = key[-2:] if key.isdigit() and int(key) < 2000 else key
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, 104, 10, 30, rotation=-6.0)  # the number says the decade
            if len(number) <= 2:  # over the cover, so it stays whole
                self.text(number, 92, 0, y=-10, right=-6, tone="accent", shadow=True)
            else:
                self.text(number, 44, 0, y=2, right=10, tone="accent", shadow=True)
        elif kind == "radio":
            paths = pick_covers(tracks, 3, by_artist=True)
            for path in pick_covers(tracks, 3):  # fewer authors than circles: other albums fill them
                if len(paths) < 3 and path not in paths:
                    paths.append(path)
            for path, (x, y) in zip(paths, ((14, 18), (48, 30), (82, 14))):
                self.cover(path, 58, x, y, round_=True)
            self.name(mix["title"], room=50)
        elif kind == "artist":
            # the author's cover over the whole card, the name on a slanted band of its color (BroNik: option 2,
            # the picture instead of the grid); above the solid band, a see-through one of the same color
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, size, 0, 0, framed=False, radius=0)
            self.ops.append((self.xform, "bands", size))
            self.banded = True
            self.text(mix["title"], 15, 10, bottom=10, width=size - 60, lines=1, tone="band")
        elif kind == "deep":
            paths = pick_covers(tracks, 3)
            self.faded = True
            for path, (x, y, turn) in zip(paths, ((14, 24, -8.0), (46, 14, 4.0), (78, 26, 12.0))):
                self.cover(path, 58, x, y, rotation=turn)
            self.name(mix["title"])
        elif kind == "loved":
            paths = pick_covers(tracks, 3)
            paths += [paths[0] if paths else None] * (3 - len(paths))
            self.cover(paths[0], 54, 51, 40, rotation=45.0, framed=False, radius=6)
            self.cover(paths[1], 42, 33, 22, round_=True, framed=False)
            self.cover(paths[2], 42, 69, 22, round_=True, framed=False)
            self.name(mix["title"])
        elif kind == "fresh":
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, 92, (size - 92) // 2, 12, framed=False, radius=10)
            self.ops.append((self.xform, "seal", (size - 92) // 2, 12, 92, 10))
            badge = self.text("NEW", 10, 0, y=6, right=10, tone="badge")
            badge.setPadding(_dp(7), _dp(2), _dp(7), _dp(2))
            self.name(mix["title"])
        else:
            paths = pick_covers(tracks, 3)
            for path, (x, y, turn, side) in zip(paths, ((20, 34, -20.0, 50), (82, 34, 20.0, 50), (44, 16, 0.0, 62))):
                self.cover(path, side, x, y, rotation=turn)
            self.name(mix["title"])

    # -- the picture

    def request(self):
        """The kept picture, or one drawn by the drawing thread; either way the texts get the cover's color."""
        mix = self.mix
        owner = self.owner
        width, height = self.hero or self.shape or (self.size, self.size)
        theme = (owner.color("surfaceContainer"), owner.color("text"), owner.color("textSecondary"),
                 owner.color("accent"))
        first = pick_covers(mix["tracks"], 1, by_artist=mix.get("kind") == "radio")
        key = (datetime.date.today().toordinal() * 100 + ART_VERSION, mix.get("kind"), mix.get("key"), mix["title"], len(mix["tracks"]),
               tuple(t["path"] for t in mix["tracks"][:3]), width, height, theme[0], len(self.ops), self.hero is not None)
        with _lock:
            kept = _pictures.get(key)
            if kept is not None:
                _pictures.move_to_end(key)
        if kept is not None:
            self.show(kept)
            return
        job = dict(ops=list(self.ops), width=width, height=height, theme=theme, faded=self.faded,
                   hero=self.hero is not None,
                   first=first[0] if first else None, covers=owner.data.covers,
                   density=float(owner.context.getResources().getDisplayMetrics().density),
                   done=lambda result: run_on_ui_thread(lambda: self.mix is mix and self.show(result)),
                   report=lambda e: owner.plugin.report("mix picture", e))
        _enqueue(key, job)

    def show(self, result):
        bitmap, color = result
        if bitmap is not None:
            self.image.setImageBitmap(bitmap)
        self.paint(color)

    def paint(self, color):
        """The texts in shades of the cover's color (the theme's before it is known); the square's own
        background is what shows while the picture is drawn."""
        owner = self.owner
        from_cover = color is not None
        if from_cover:
            self.color = color
            if self.listener is not None:
                self.listener(color)
            shade = _gray(color) if self.faded else color
        else:
            shade = owner.color("surfaceContainer")
        base, light, soft, accent = tones(shade, from_cover, owner)
        self.square.setBackground(owner.rounded(base, _dp(self.radius)))
        band_ink = light
        if self.banded:
            band = shade if from_cover else owner.color("surfaceContainer")
            band_ink = _band_ink(band)
        for view, tone in self.texts:
            if tone == "badge":
                view.setTextColor(base)
                view.setBackground(owner.rounded(light, _dp(8)))
            else:
                view.setTextColor({"light": light, "soft": soft, "accent": accent, "white": WHITE, "band": band_ink}.get(tone, light))


def tones(color, from_cover, owner=None, theme=None):
    """(base, light, soft, accent): the card's background and its texts' colors from one color."""
    if from_cover:
        return (_blend(color, BLACK, 0.5), _blend(color, WHITE, 0.86), _blend(color, WHITE, 0.62),
                _blend(color, WHITE, 0.25))
    if theme is None:
        theme = (owner.color("surfaceContainer"), owner.color("text"), owner.color("textSecondary"), owner.color("accent"))
    return theme[0], theme[1], theme[2], theme[3]


def _band_ink(band):
    dark = float(jclass("androidx.core.graphics.ColorUtils").calculateLuminance(band)) > 0.45
    return _blend(band, BLACK, 0.8) if dark else _blend(band, WHITE, 0.92)


# -- the drawing thread

def _enqueue(key, job):
    with _queue_lock:
        for index, (waiting, _) in enumerate(_queue):
            if waiting == key:  # asked again (the card was drawn anew): the newer view gets it
                _queue[index] = (key, job)
                break
        else:
            _queue.append((key, job))
        if _worker[0] is None or not _worker[0].is_alive():
            _worker[0] = threading.Thread(target=_work, name="sculpt-mix-art", daemon=True)
            _worker[0].start()


def _work():
    while True:
        with _queue_lock:
            if not _queue:
                _worker[0] = None
                return
            key, job = _queue.pop(0)
        try:
            result = _from_disk(key)
            drawn = result is None
            if drawn:
                result = render(job)
        except Exception as e:
            job["report"](e)
            continue
        with _lock:
            _pictures[key] = result
            heroes = [k for k in _pictures if k[-1]]  # a hero is screen-wide: a few MB
            for old in heroes[:-HEROES_KEPT]:
                del _pictures[old]
            while len(_pictures) > PICTURES_KEPT:
                _pictures.popitem(last=False)
        job["done"](result)
        if drawn:
            try:
                _to_disk(key, result)
            except Exception as e:
                job["report"](e)


def _folder():
    """The folder of kept pictures, its list read once; files of past days are deleted then."""
    if _saved_folder[0] is not None:
        return _saved_folder[0]
    from .storage import cache_dir
    folder = os.path.join(cache_dir(), "mix_art")
    os.makedirs(folder, exist_ok=True)
    old = time.time() - SAVED_DAYS * 86400
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if os.path.getmtime(path) < old or not name.endswith(".jpg"):
                os.remove(path)
                continue
        except OSError:
            continue
        digest, _, color = name[:-4].partition("_")
        _saved[digest] = (path, None if color in ("", "n") else int(color))
    _saved_folder[0] = folder
    return folder


def _digest(key):
    return hashlib.sha1(repr(key).encode("utf-8")).hexdigest()


def _from_disk(key):
    """(Bitmap, color) kept on disk for this key, or None."""
    _folder()
    found = _saved.get(_digest(key))
    if found is None:
        return None
    bitmap = jclass("android.graphics.BitmapFactory").decodeFile(found[0])
    return None if bitmap is None else (bitmap, found[1])


def _to_disk(key, result):
    """Keeps a drawn picture: a JPEG (the picture has no see-through parts), its color in the name."""
    bitmap, color = result
    if bitmap is None:
        return
    folder = _folder()
    digest = _digest(key)
    path = os.path.join(folder, "%s_%s.jpg" % (digest, "n" if color is None else int(color)))
    stream = jclass("java.io.FileOutputStream")(path + ".tmp")
    try:
        bitmap.compress(jclass("android.graphics.Bitmap$CompressFormat").JPEG, 92, stream)
    finally:
        stream.close()
    os.replace(path + ".tmp", path)
    _saved[digest] = (path, color)


def _load(covers, path, px, cache):
    """A cover's bitmap about px wide (read from the song now if it was not yet), None without a cover."""
    if path is None:
        return None
    found = cache.get(path)
    if found is not None and found[1] >= px:
        return found[0]
    known, jpg = covers.cached(path)
    if not known:
        covers.ensure(path)
        known, jpg = covers.cached(path)
    if jpg is None:
        return None
    Factory = jclass("android.graphics.BitmapFactory")
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inJustDecodeBounds = True
    Factory.decodeFile(jpg, options)
    sample = 1
    while min(options.outWidth, options.outHeight) // (sample * 2) >= px:
        sample *= 2
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inSampleSize = sample
    bitmap = Factory.decodeFile(jpg, options)
    if bitmap is None:
        return None
    cache[path] = (bitmap, min(bitmap.getWidth(), bitmap.getHeight()))
    return bitmap


def _turned(x, y, dx, dy):
    """(x, y) moved by (dx, dy) of the turned grid."""
    turn = math.radians(TURN)
    return x + dx * math.cos(turn) - dy * math.sin(turn), y + dx * math.sin(turn) + dy * math.cos(turn)


def _cells(width, height, cell, gap, ox, oy, shifts, first_column):
    """Centers of a turned grid's cells over a width x height place, a cell's center at (ox, oy), row by row:
    (cells in sight, cells showing only a sliver). first_column 0 leaves out the cells left of that one."""
    step = cell + gap
    reach = int(math.hypot(width, height) / step) + 2
    outer = cell / 2.0 * (abs(math.cos(math.radians(TURN))) + abs(math.sin(math.radians(TURN))))
    inner = cell * 0.25  # a cell whose center is this far outside still shows a good part of it
    seen, slivers = [], []
    for row in range(-reach, reach + 1):
        shift = shifts[row % len(shifts)] * step / 60.0
        for column in range(-reach if first_column is None else first_column, reach + 1):
            x, y = _turned(ox, oy, column * step + shift, row * step)
            if -outer < x < width + outer and -outer < y < height + outer:
                if -inner < x < width + inner and -inner < y < height + inner:
                    seen.append((x, y))
                else:
                    slivers.append((x, y))
    return seen, slivers


def _with_covers(covers, paths):
    """The paths whose songs have a cover (read now if they were not yet); the grid shows no empty cells."""
    found = []
    for path in paths:
        if path is None:
            continue
        known, jpg = covers.cached(path)
        if not known:
            covers.ensure(path)
            known, jpg = covers.cached(path)
        if jpg is not None:
            found.append(path)
    return found


def render(job):
    """One mix's picture as a bitmap and the cover's color (None without one). On the drawing thread."""
    density = job["density"]
    covers = job["covers"]
    theme = job["theme"]
    color = None
    if job["first"] is not None:
        known, jpg = covers.cached(job["first"])
        if not known:
            covers.ensure(job["first"])
            known, jpg = covers.cached(job["first"])
        if jpg is not None:
            color = cover_color(jpg)
    shade = color
    if shade is not None and job["faded"]:
        shade = _gray(shade)
    base, light, _, _ = tones(shade, shade is not None, theme=theme)
    width, height = job["width"], job["height"]
    Bitmap = jclass("android.graphics.Bitmap")
    bitmap = Bitmap.createBitmap(max(1, int(width * density)), max(1, int(height * density)),
                                 jclass("android.graphics.Bitmap$Config").ARGB_8888)
    canvas = jclass("android.graphics.Canvas")(bitmap)
    canvas.drawColor(jint(base))
    Paint = jclass("android.graphics.Paint")
    RectF = jclass("android.graphics.RectF")
    Path = jclass("android.graphics.Path")
    CW = jclass("android.graphics.Path$Direction").CW
    picture = Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG)
    if job["faded"]:
        matrix = jclass("android.graphics.ColorMatrix")()
        matrix.setSaturation(0.45)  # faded, with a little color left (BroNik)
        picture.setColorFilter(jclass("android.graphics.ColorMatrixColorFilter")(matrix))
        picture.setAlpha(235)
    fill = Paint(Paint.ANTI_ALIAS_FLAG)
    cache = {}
    d = density

    def tile(path, side, corner, round_):
        """A cover in a box centered at the canvas origin, clipped round or to rounded corners."""
        half = side * d / 2.0
        box = RectF(-half, -half, half, half)
        clip = Path()
        if round_:
            clip.addCircle(0.0, 0.0, half, CW)
        else:
            clip.addRoundRect(box, corner * d, corner * d, CW)
        canvas.save()
        canvas.clipPath(clip)
        bitmap_ = _load(covers, path, int(side * d), cache)
        if bitmap_ is None:
            canvas.drawColor(jint(theme[0]))
        else:
            canvas.drawBitmap(bitmap_, None, box, picture)
        canvas.restore()

    def mosaic(place, paths, cell, cx, cy, side):
        """Covers on the cells place(cell) gives, cells grown until each cover in sight shows once; with too few
        covers for that, one cover of side dp centered at (cx, cy), not turned."""
        count = len(paths)
        found = None
        while count > 1 and cell <= side * 1.4:
            seen, slivers = place(cell)
            spare = int(count * SPARE)
            if len(seen) <= count + spare and len(seen) + len(slivers) <= count + spare + 1:  # one sliver may repeat
                found = seen + slivers
                break
            cell *= 1.12
        if found is None:
            canvas.save()
            canvas.translate(cx * d, cy * d)
            tile(paths[0] if paths else None, side, 0, False)
            canvas.restore()
            return
        corner = min(14.0, max(7.0, cell * 0.14))
        for index, (x, y) in enumerate(found):  # rows in order: a cover comes again only after all the others
            canvas.save()
            canvas.translate(x * d, y * d)
            canvas.rotate(TURN)
            tile(paths[index % count], cell, corner, False)
            canvas.restore()

    for op in job["ops"]:
        xform, kind, args = op[0], op[1], op[2:]
        canvas.save()
        area_w, area_h = width, height
        if xform is not None:  # the card's picture made large in a hero's middle
            cx, cy, scale = xform
            canvas.translate(cx * d, cy * d)
            canvas.scale(scale, scale)
            canvas.translate(-78.0 * d, -78.0 * d)
            area_w = area_h = 156
        if kind == "cover":
            path, side, x, y, rotation, round_, framed, radius = args
            corner = side / 2.0 if round_ else (8 if radius is None else radius)
            canvas.translate((x + side / 2.0) * d, (y + side / 2.0) * d)
            canvas.rotate(rotation)
            if framed:
                outer = (side / 2.0 + BORDER) * d
                fill.setColor(jint(base))
                rim = (corner + BORDER) * d
                if round_:
                    canvas.drawCircle(0.0, 0.0, outer, fill)
                else:
                    canvas.drawRoundRect(RectF(-outer, -outer, outer, outer), rim, rim, fill)
            tile(path, side, corner, round_)
        elif kind == "grid":
            paths, gw, gh, cell = args[:4]
            gap = 6 if cell < 56 else 8
            shifts = (0, -14, -6, -19)  # dp each row is moved left (BroNik: a small shift)
            mosaic(lambda c: _cells(area_w, area_h, c, gap, gw / 2.0, gh / 2.0, shifts, None),
                   _with_covers(covers, paths), cell, area_w / 2.0, area_h / 2.0, max(area_w, area_h))
        elif kind == "block":
            paths, columns, rows, cell, cx, cy = args[:6]
            edge = len(args) > 6 and args[6]  # a playlist card's: the block starts at its left edge, cells grow right
            gap = 6
            step = cell + gap
            box_w, box_h = columns * step - gap, rows * step - gap  # even rows, no shift (BroNik)
            corner = _turned(cx, cy, -box_w / 2.0, -box_h / 2.0)  # the box's top left

            def place(c):
                ox, oy = _turned(corner[0], corner[1], c / 2.0, c / 2.0)
                return _cells(area_w, area_h, c, gap, ox, oy, (0,), 0 if edge else None)
            left = cx - box_w / 2.0 if edge else 0.0
            side = max(area_h, area_w - left)
            mosaic(place, _with_covers(covers, paths), cell, area_w - side / 2.0, area_h / 2.0, side)
        elif kind == "side":
            x0, x1 = args
            fill.setShader(jclass("android.graphics.LinearGradient")(x0 * d, 0.0, x1 * d, 0.0, jint(base),
                                                                    jint(_alpha(base, 0)),
                                                                    jclass("android.graphics.Shader$TileMode").CLAMP))
            canvas.drawRect(0.0, 0.0, x1 * d, area_h * d, fill)
            fill.setShader(None)
        elif kind == "fade":
            top, tall = args
            span = tall * d
            y0 = 0.0 if top else area_h * d - span
            first, last = (_alpha(base, 175), _alpha(base, 0)) if top else (_alpha(base, 0), _alpha(base, 175))
            fill.setShader(jclass("android.graphics.LinearGradient")(0.0, y0, 0.0, y0 + span, jint(first), jint(last),
                                                                    jclass("android.graphics.Shader$TileMode").CLAMP))
            canvas.drawRect(0.0, y0, area_w * d, y0 + span, fill)
            fill.setShader(None)
        elif kind == "veil":
            canvas.drawColor(jint(_alpha(base, args[0])))
        elif kind == "bands":
            size = args[0]
            band = shade if shade is not None else theme[0]
            for top, tall, alpha in ((size - 58, 22, 190), (size - 38, 70, 255)):  # see-through ~75% (BroNik)
                canvas.save()
                canvas.translate((size / 2.0) * d, (top + tall / 2.0) * d)
                canvas.rotate(-8.0)
                fill.setColor(jint(_alpha(band, alpha)))
                half_w, half_h = (size + 40) / 2.0 * d, tall / 2.0 * d
                canvas.drawRect(-half_w, -half_h, half_w, half_h, fill)
                canvas.restore()
        elif kind == "seal":
            x, y, side, corner = args
            stroke = Paint(Paint.ANTI_ALIAS_FLAG)
            stroke.setStyle(Paint.Style.STROKE)
            stroke.setStrokeWidth(2.0 * d)
            stroke.setColor(jint(_alpha(light, 150)))
            canvas.drawRoundRect(RectF((x + 1) * d, (y + 1) * d, (x + side - 1) * d, (y + side - 1) * d),
                                 corner * d, corner * d, stroke)
        canvas.restore()
    for kept, _ in cache.values():
        kept.recycle()
    return bitmap, color
