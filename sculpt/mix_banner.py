# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""A mix card as Mornye draws its Top Picks (lib/widgets/mornye_mix_banner.dart; ID-16): a tall 3:4 card, a soft
field of one of six palettes, the mix's name large and white in the middle, a small line over the authors at the
bottom. No covers and no play button on it.

Mornye flows a silk shader through the field; here it stands still: the two tones as a diagonal wash, the light and
the shade as two soft blooms placed by the mix's seed, and the caption's shade at the bottom. All of it plain
drawables, so nothing is drawn per frame and nothing waits for a thread."""

from java import jarray, jclass, jint

from .common import _dp
from .i18n import tr

# (start, end, glow, depth): Amber, Rose, Violet, Ocean, Teal, Ember, as in Mornye
PALETTES = (
    (0xFFF7A823, 0xFFDF5F12, 0xFFFFDC55, 0xFFB8320C),
    (0xFFF0507A, 0xFFAE1450, 0xFFFFA08F, 0xFF6B1258),
    (0xFF7A5CF0, 0xFF3A219E, 0xFFC993FF, 0xFF1F1566),
    (0xFF1F9FE0, 0xFF0D50B4, 0xFF82E4F2, 0xFF0B2E7C),
    (0xFF1CAE9C, 0xFF0F6569, 0xFF58D6C0, 0xFF1E4E4F),
    (0xFFEE4A3A, 0xFF9C1D22, 0xFFFFA45C, 0xFF5E1030),
)
RADIUS = 12  # dp, Mornye's radiusCard
GAP = 16  # dp between the cards
WHITE = -1


def _signed(color):
    return color - 0x100000000 if color >= 0x80000000 else color


def _alpha(color, alpha):
    return _signed((color & 0xFFFFFF) | (int(alpha) << 24))


def seed(key):
    """FNV-1a of the mix's key, as mornyeBannerSeed: the same mix keeps its palette from one day to the next."""
    value = 0x811C9DC5
    for char in key:
        value = ((value ^ ord(char)) * 0x01000193) & 0xFFFFFFFF
    return value


def seeds(keys):
    """A seed for each card of a shelf; a card that lands on its left neighbor's palette takes the next one."""
    found = []
    for key in keys:
        value = seed(key)
        if found and value % len(PALETTES) == found[-1] % len(PALETTES):
            value += 1
        found.append(value)
    return found


def key_of(mix):
    return "%s:%s:%s" % (mix.get("kind") or "", mix.get("key") or "", mix["title"])


def title_size(title, width):
    """mornyeBannerTitleSize: as large as the longest word allows on one line, the whole name in three lines."""
    words = title.split()
    longest = max([len(w) for w in words] + [1])
    line = (width - 40) / 0.58
    return max(11.0, min(width * 0.17, line / longest, line * 2.4 / max(1, len(title))))


def card_width(owner):
    """dp: min(61% of the width, 280), as Mornye sizes its picks on a phone."""
    density = float(owner.context.getResources().getDisplayMetrics().density)
    return int(min(owner.screen_width() / density * 0.61, 280))


class Banner:
    """One card; the views stay and bind() gives them another mix."""

    def __init__(self, owner, width):
        self.owner = owner
        self.width = width
        self.height = int(round(width * 4 / 3.0))
        context = owner.context
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        TextView = jclass("android.widget.TextView")
        bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        self.view = Frame(context)
        self.view.setClipToOutline(True)
        self.seed = None
        title = self.title = TextView(context)
        title.setTextColor(WHITE)
        title.setTypeface(bold)
        title.setGravity(17)
        title.setMaxLines(3)
        title.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        title.setIncludeFontPadding(False)
        title.setLineSpacing(0.0, 1.04)
        place = Params(-1, -2)
        place.gravity = 17
        place.leftMargin = place.rightMargin = _dp(20)
        self.view.addView(title, place)
        column = jclass("android.widget.LinearLayout")(context)
        column.setOrientation(1)
        self.eyebrow = TextView(context)
        self.subtitle = TextView(context)
        for label, alpha, lines in ((self.eyebrow, 209, 1), (self.subtitle, 255, 2)):  # white at 82% over the authors
            label.setTextSize(1, 13.0)
            label.setTextColor(_alpha(0xFFFFFF, alpha))
            label.setMaxLines(lines)
            label.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            label.setIncludeFontPadding(False)
            column.addView(label, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))
        self.subtitle.setTypeface(bold)  # w500 in Mornye; the client has no medium face
        place = Params(-1, -2)
        place.gravity = 0x53  # bottom | left
        place.leftMargin = place.rightMargin = place.bottomMargin = _dp(16)
        self.view.addView(column, place)

    def field(self, value):
        """The palette's wash, its light and shade blooms, and the caption's shade, as one LayerDrawable."""
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
        start, end, glow, depth = PALETTES[value % len(PALETTES)]
        w, h = _dp(self.width), _dp(self.height)
        base = GradientDrawable(Orientation.TL_BR, jarray(jint)([_signed(start), _signed(end)]))
        base.setCornerRadius(float(_dp(RADIUS)))  # the card's outline comes from the first layer
        layers = [base]
        # the blooms sit where the seed's bytes put them: the light in the upper part, the shade in the lower
        for color, alpha, x, y, reach in ((glow, 150, ((value >> 8) & 0xFF) / 255.0, 0.12 + ((value >> 4) & 0xF) / 60.0, 0.75),
                                          (depth, 170, 1.0 - ((value >> 16) & 0xFF) / 255.0, 0.78 + ((value >> 12) & 0xF) / 80.0, 0.85)):
            bloom = GradientDrawable()
            bloom.setGradientType(1)  # radial
            bloom.setColors(jarray(jint)([_alpha(color, alpha), _alpha(color, alpha // 3), _alpha(color, 0)]))
            bloom.setGradientCenter(float(x), float(y))
            bloom.setGradientRadius(float(w * reach))
            layers.append(bloom)
        caption = GradientDrawable(Orientation.TOP_BOTTOM, jarray(jint)([0, _alpha(0, 66)]))  # black 0 -> 26%
        layers.append(caption)
        Drawable = jclass("android.graphics.drawable.Drawable")
        layer = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)(layers))
        layer.setLayerInset(len(layers) - 1, 0, int(h * 0.68), 0, 0)
        return layer

    def bind(self, mix, value):
        if value != self.seed:
            self.seed = value
            self.view.setBackground(self.field(value))
        name = mix["title"]
        self.title.setTextSize(1, float(title_size(name, self.width)))
        self.title.setLetterSpacing(-0.6 / max(11.0, title_size(name, self.width)))
        self.title.setText(name)
        self.eyebrow.setText(tr("Радио") if mix.get("kind") == "radio" else tr("Сделано для тебя"))
        self.subtitle.setText(mix.get("subtitle") or "")
        self.subtitle.setVisibility(0 if mix.get("subtitle") else 8)
