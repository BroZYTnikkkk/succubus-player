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

Built once when the shelf changes (once a day), never per frame. The card's color is a real pixel of the first
cover (BroNik: colors only from the cover's own pixels), found off the UI thread and kept."""

import colorsys
import threading

from android_utils import run_on_ui_thread
from java import jarray, jclass, jint

from .common import _dp
from .i18n import tr

BLACK = -16777216
WHITE = -1
BORDER = 3  # dp of the card's color around a framed cover

_colors = {}  # jpeg path -> a pixel's color
_lock = threading.Lock()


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
    """Draws one mix into a card's square (a FrameLayout of size x size dp)."""

    def __init__(self, owner, square, size, radius, hero=None):
        self.owner = owner
        self.hero = hero  # (width, height) dp: the picture over a whole mix screen's top, with more covers in it
        self.bare = False  # no small texts (the hero's: the screen names the mix itself)
        self.context = owner.context
        self.square = square
        self.size = size
        self.radius = radius
        self.mix = None
        self.frames = []  # views drawn in the card's color: (view, radius)
        self.texts = []  # (TextView, "light" or "soft")
        self.overlay = None
        self.covers = []
        self.faded = False
        self.band = None
        self.glass = None
        self.fades = []
        self.color = None
        self.listener = None  # told the cover's color once it is found (the mix screen's header)

    # -- pieces

    def cover(self, path, side, x, y, rotation=0.0, round_=False, framed=True, radius=None):
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        corner = side / 2.0 if round_ else (8 if radius is None else radius)
        image = self.owner.cover_view(corner, side)
        self.owner.bind_cover(image, path, side)
        self.covers.append(image)
        if framed:
            holder = Frame(self.context)
            holder.setPadding(_dp(BORDER), _dp(BORDER), _dp(BORDER), _dp(BORDER))
            holder.addView(image, Params(_dp(side), _dp(side)))
            self.frames.append((holder, corner + BORDER))
            view, outer = holder, side + 2 * BORDER
            x, y = x - BORDER, y - BORDER
        else:
            view, outer = image, side
        place = Params(_dp(outer), _dp(outer))
        place.leftMargin = _dp(x)
        place.topMargin = _dp(y)
        view.setRotation(float(rotation))
        self.square.addView(view, place)
        return image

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

    def grid(self, paths, width=None, height=None, cell=46):
        """The covers in rows, turned a little and wider than the place, so it is cut at the edges. Each row is
        pushed sideways by its own amount and starts at another place of the list, so no two rows look the same
        (BroNik: the top and bottom rows were one row twice). The card has 5 x 4; a hero as many as cover it."""
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        width = width or self.size
        height = height or self.size
        gap = 6 if cell < 56 else 8
        step = cell + gap
        if width == self.size and height == self.size and cell == 46:
            columns, rows = 5, 4
        else:  # turned by 14 degrees, the box must still cover the corners
            columns = int((width * 1.06 + height * 0.3) / step) + 2
            rows = int((height * 1.06 + width * 0.3) / step) + 1
        shifts = (0, -14, -6, -19)  # dp each row is moved left (BroNik: a small shift)
        room = -min(shifts)
        box_w, box_h = columns * step - gap + room, rows * step - gap
        box = Frame(self.context)
        count = len(paths)
        for row in range(rows):
            start = (row * 7 + (row // 4) * 3) % count if count else 0
            for column in range(columns):
                image = self.owner.cover_view(8 if cell < 56 else 10, cell)
                self.owner.bind_cover(image, paths[(start + column) % count] if count else None, cell)
                self.covers.append(image)
                place = Params(_dp(cell), _dp(cell))
                place.leftMargin = _dp(column * step + shifts[row % 4] + room)
                place.topMargin = _dp(row * step)
                box.addView(image, place)
        place = Params(_dp(box_w), _dp(box_h))
        place.leftMargin = _dp((width - box_w) // 2)
        place.topMargin = _dp((height - box_h) // 2)
        box.setRotation(-14.0)
        self.square.addView(box, place)

    def fade(self, top, height):
        """A soft wash of the card's color under a text on bare covers: strongest at the card's edge."""
        view = jclass("android.view.View")(self.context)
        place = jclass("android.widget.FrameLayout$LayoutParams")(-1, _dp(height))
        place.gravity = 0x30 if top else 0x50  # top or bottom
        self.square.addView(view, place)
        self.fades.append((view, top))

    def veil(self, alpha=158):
        self.veil_alpha = alpha
        self.overlay = jclass("android.view.View")(self.context)
        self.square.addView(self.overlay, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))

    # -- the kinds

    def draw(self, mix):
        self.square.removeAllViews()
        self.mix = mix
        self.frames, self.texts, self.covers = [], [], []
        self.overlay = None
        self.band = None
        self.glass = None
        self.fades = []
        self.faded = False
        if self.hero is not None:
            self.draw_hero(mix)
        else:
            self.compose(mix)
        self.paint(self.owner.color("surfaceContainer"))
        self.find_color()

    def draw_hero(self, mix):
        """The card's picture made large for the top of the mix's screen, with more covers: the grids fill it,
        the author's cover fills it, and the other pictures stand large over a dim grid of the mix's covers."""
        width, height = self.hero
        tracks = mix["tracks"]
        kind = mix.get("kind")
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        if kind in ("genre", "year"):
            self.grid(pick_covers(tracks, 30), width, height, cell=72)
            self.fade(True, 120)
            big = mix["title"].upper() if kind == "genre" else (mix.get("key") or mix["title"])
            self.text(big, 40 if len(big) > 9 else 56, 20, y=18, width=width - 40, lines=2, tone="white", shadow=True)
            return
        if kind == "artist":
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, width, 0, (height - width) // 2, framed=False, radius=0)
            return
        self.grid(pick_covers(tracks, 30), width, height, cell=64)
        self.veil(205)
        inner = Frame(self.context)
        side = self.size
        place = Params(_dp(side), _dp(side))
        place.leftMargin = _dp((width - side) // 2)
        place.topMargin = _dp((height - side) // 2)
        scale = float(height - 40) / side
        inner.setScaleX(scale)
        inner.setScaleY(scale)
        self.square.addView(inner, place)
        outer, self.square = self.square, inner
        self.bare = True
        try:
            self.compose(mix)
        finally:
            self.square = outer
            self.bare = False

    def compose(self, mix):
        tracks = mix["tracks"]
        kind = mix.get("kind")
        size = self.size
        if kind in ("genre", "year"):
            self.grid(pick_covers(tracks, 12))  # the covers bare (BroNik: no color over them)
            big = mix["title"] if kind == "genre" else mix.get("key") or mix["title"]
            big = big.upper() if kind == "genre" else big
            long_ = len(big) > 7
            self.fade(True, 80 if long_ else 60)  # just a little color under the texts (BroNik)
            self.fade(False, 44)
            self.text(big, 26 if long_ else 34, 10, y=9, width=size - 20, lines=2 if long_ else 1, tone="white",
                      shadow=True)
            if self.bare:
                pass
            elif kind == "genre":  # the authors: one quiet line, the genre's name says the rest
                self.text(mix["subtitle"], 11, 10, bottom=12, width=size - 10 - 52, bold=False, tone="white",
                          shadow=True)
            else:
                self.text(tr("Новое за год"), 14, 10, bottom=9, width=size - 66, tone="white", shadow=True)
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
            # the picture instead of the grid)
            paths = pick_covers(tracks, 1)
            self.cover(paths[0] if paths else None, size, 0, 0, framed=False, radius=0)
            Params = jclass("android.widget.FrameLayout$LayoutParams")
            # above the solid band, a see-through one of the same color and slant (BroNik)
            for top, height in ((size - 58, 22), (size - 38, 70)):
                band = jclass("android.view.View")(self.context)
                place = Params(_dp(size + 40), _dp(height))
                place.leftMargin, place.topMargin = _dp(-20), _dp(top)
                band.setRotation(-8.0)
                self.square.addView(band, place)
                self.glass, self.band = (band, None) if self.glass is None else (self.glass, band)
            self.text(mix["title"], 15, 10, bottom=10, width=size - 60, lines=1, tone="band")
        elif kind == "deep":
            paths = pick_covers(tracks, 3)
            for path, (x, y, turn) in zip(paths, ((14, 24, -8.0), (46, 14, 4.0), (78, 26, 12.0))):
                self.cover(path, 58, x, y, rotation=turn)
            self.faded = True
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
            seal = jclass("android.view.View")(self.context)
            place = jclass("android.widget.FrameLayout$LayoutParams")(_dp(92), _dp(92))
            place.leftMargin, place.topMargin = _dp((size - 92) // 2), _dp(12)
            self.square.addView(seal, place)
            self.frames.append((seal, -10))  # an outline, not a fill: see paint
            badge = self.text("NEW", 10, 0, y=6, right=10, tone="badge")
            badge.setPadding(_dp(7), _dp(2), _dp(7), _dp(2))
            self.name(mix["title"])
        else:
            paths = pick_covers(tracks, 3)
            for path, (x, y, turn, side) in zip(paths, ((20, 34, -20.0, 50), (82, 34, 20.0, 50), (44, 16, 0.0, 62))):
                self.cover(path, side, x, y, rotation=turn)
            self.name(mix["title"])

    # -- the color

    def find_color(self):
        mix = self.mix
        paths = pick_covers(mix["tracks"], 1, by_artist=mix.get("kind") == "radio")
        if not paths:
            return
        known, jpg = self.owner.data.covers.cached(paths[0])
        if jpg is None:
            if not known:  # not read yet: asked again once it is
                run_on_ui_thread(lambda: self.mix is mix and self.find_color(), 1500)
            return

        def work():
            try:
                color = cover_color(jpg)
            except Exception as e:
                self.owner.plugin.report("mix color", e)
                return
            if color is not None:
                run_on_ui_thread(lambda: self.mix is mix and self.paint(color, True))

        threading.Thread(target=work, name="sculpt-mix-color", daemon=True).start()

    def paint(self, color, from_cover=False):
        """Everything in the card in shades of one color: dark under the light text."""
        owner = self.owner
        if from_cover:
            self.color = color
            if self.listener is not None:
                self.listener(color)
        if self.faded:
            color = _gray(color)
        base = _blend(color, BLACK, 0.5) if from_cover else color
        light = _blend(color, WHITE, 0.86) if from_cover else owner.color("text")
        soft = _blend(color, WHITE, 0.62) if from_cover else owner.color("textSecondary")
        accent = _blend(color, WHITE, 0.25) if from_cover else owner.color("accent")
        self.square.setBackground(owner.rounded(base, _dp(self.radius)))
        for view, corner in self.frames:
            if corner < 0:  # the sealed cover's outline
                view.setBackground(jclass("android.graphics.drawable.GradientDrawable")())
                outline = view.getBackground()
                outline.setCornerRadius(float(_dp(-corner)))
                outline.setStroke(_dp(2), _alpha(light, 150))
            else:
                view.setBackground(owner.rounded(base, _dp(corner)))
        if self.overlay is not None:
            self.overlay.setBackgroundColor(_alpha(base, getattr(self, "veil_alpha", 158)))
        Gradient = jclass("android.graphics.drawable.GradientDrawable")
        Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
        for view, top in self.fades:
            view.setBackground(Gradient(Orientation.TOP_BOTTOM if top else Orientation.BOTTOM_TOP,
                                        jarray(jint)([_alpha(base, 120), _alpha(base, 0)])))
        band_ink = light
        if self.band is not None:
            band = color if from_cover else owner.color("surfaceContainer")
            self.band.setBackgroundColor(band)
            if self.glass is not None:
                self.glass.setBackgroundColor(_alpha(band, 190))  # about 75% (BroNik)
            dark = float(jclass("androidx.core.graphics.ColorUtils").calculateLuminance(band)) > 0.45
            band_ink = _blend(band, BLACK, 0.8) if dark else _blend(band, WHITE, 0.92)
        for view, tone in self.texts:
            if tone == "badge":
                view.setTextColor(base)
                view.setBackground(owner.rounded(light, _dp(8)))
            else:
                view.setTextColor({"light": light, "soft": soft, "accent": accent, "white": WHITE, "band": band_ink}.get(tone, light))
        if self.faded:
            matrix = jclass("android.graphics.ColorMatrix")()
            matrix.setSaturation(0.45)  # faded, with a little color left (BroNik)
            fade = jclass("android.graphics.ColorMatrixColorFilter")(matrix)
            for image in self.covers:
                image.getImageReceiver().setColorFilter(fade)
                image.setAlpha(0.92)
