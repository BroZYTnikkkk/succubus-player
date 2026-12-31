# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The player's own sheets, in place of the client's plain AlertDialog: a big icon in a soft halo, a title, the text
(long text in a plate), any view (a field, a list) and wide buttons. Behind them the screen is blurred and tinted in
the sheet's colors, unless blur is off in the client's power saving (then the client's plain dim).

Two shapes: a panel from the bottom (questions, lists) and a card in the middle of the screen (center=True; ask_text
uses it: one line to type). Opened from a player screen (owner given) they take the player's colors, the ones of the
cover; opened over the chats they take Telegram's theme. Modules get this file through player.part("sheets").

    confirm(context, title, text, button, action, owner=owner, icons=("msg_delete",), danger=True)
    ask_text(context, title, value, button, done, owner=owner, hint=tr("Название"))
    pick(context, title, options, current, chosen, owner=owner, text=hint)
"""

from android_utils import OnClickListener, run_on_ui_thread
from java import cast, dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from . import m3e
from .common import _dp, _log, sculpt_method, soft_edges
from .i18n import tr

PLAYER_ICON = ("MeruTheSuccubus7", 44)  # metainfo.yml: icon
WARNING_RED = 0xFFE53935 - (1 << 32)  # not the theme's red: some themes make it purple, and danger must look like it
BLACK = -16777216
PRESSED = 16842919  # android.R.attr.state_pressed
FOCUSED = 16842908  # android.R.attr.state_focused
TRANSLUCENT = 16973840  # android.R.style.Theme_Translucent_NoTitleBar: the card's window, no frame of its own


def theme_color(name, fallback):
    try:
        theme = jclass("org.telegram.ui.ActionBar.Theme")
        return int(theme.getColor(getattr(theme, name)))
    except Exception:
        return fallback


def rounded(color, radius, stroke=0, stroke_color=0):
    plate = jclass("android.graphics.drawable.GradientDrawable")()
    plate.setColor(color)
    plate.setCornerRadius(float(radius))
    if stroke:
        plate.setStroke(stroke, stroke_color)
    return plate


def rounded_corners(color, tl, tr_r, br, bl):
    """Zero-stroke GradientDrawable with per-corner radii in px (tl, tr, br, bl)."""
    plate = jclass("android.graphics.drawable.GradientDrawable")()
    plate.setShape(0)
    plate.setStroke(0, 0)
    plate.setColor(int(color))
    plate.setCornerRadii(jarray(jfloat)([
        float(tl), float(tl),
        float(tr_r), float(tr_r),
        float(br), float(br),
        float(bl), float(bl),
    ]))
    return plate


def _owner_plugin(owner):
    if owner is None:
        return None
    plugin = getattr(owner, "plugin", None)
    if plugin is not None:
        return plugin
    parent = getattr(owner, "owner", None)
    return getattr(parent, "plugin", None) if parent is not None else None


def _owner_raw_colors(owner):
    if owner is None:
        return None
    raw = getattr(owner, "colors", None)
    if raw is not None:
        return raw
    parent = getattr(owner, "owner", None)
    if parent is not None and getattr(parent, "colors", None) is not None:
        return parent.colors
    if getattr(owner, "sheet", None) is not None and getattr(owner, "plugin", None) is not None:
        try:
            return owner.plugin.sheet_fields.get(owner.sheet, "colors")
        except Exception:
            return None
    return None


def shaded(colors, radius=0, oval=False):
    """A plate shaded from its top-left corner to the bottom-right one: colors are the two ends."""
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    corner = jclass("android.graphics.drawable.GradientDrawable$Orientation").TL_BR
    plate = GradientDrawable(corner, jarray(jint)([int(color) for color in colors]))
    if oval:
        plate.setShape(1)
    else:
        plate.setCornerRadius(float(radius))
    return plate


def with_alpha(color, alpha):
    return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(color, alpha)


def lighter(color, amount=0.16):
    return jclass("androidx.core.graphics.ColorUtils").blendARGB(color, -1, amount)


def springy(view, scale=0.97):
    """The view gives a little under the finger and springs back."""
    try:
        holder = jclass("android.animation.PropertyValuesHolder")
        animator = jclass("android.animation.ObjectAnimator")

        def to(value, duration):
            move = animator.ofPropertyValuesHolder(view, holder.ofFloat("scaleX", value),
                                                   holder.ofFloat("scaleY", value))
            move.setDuration(duration)
            return move

        states = jclass("android.animation.StateListAnimator")()
        states.addState(jarray(jint)([PRESSED]), to(scale, 90))
        states.addState(jarray(jint)([]), to(1.0, 180))
        view.setStateListAnimator(states)
    except Exception as e:
        _log("springy: %s" % e)


def pressable(view, color, radius, ripple, shine=False, outline=0):
    """A rounded plate that answers a touch with a ripple and gives under the finger. shine: the plate lightens
    toward its top-left corner (filled buttons). outline: a thin border of this color (the chosen row)."""
    mask = rounded(-1, radius)
    if shine:
        plate = shaded((lighter(color), color), radius)
    else:
        plate = rounded(color, radius, _dp(1) if outline else 0, outline)
    states = jclass("android.content.res.ColorStateList").valueOf(ripple)
    view.setBackground(jclass("android.graphics.drawable.RippleDrawable")(states, plate, mask))
    springy(view)


def drawable(context, names):
    """The first of the client's icons that exists, by name ("msg_delete"): names differ between versions."""
    resources = context.getResources()
    package = context.getPackageName()
    for name in names or ():
        ident = resources.getIdentifier(name, "drawable", package)
        if ident:
            return context.getDrawable(ident).mutate()
    return None


def glowing(context, view, size, box, color):
    """view (size dp) in the middle of a soft round glow of color, box dp across."""
    glow = jclass("android.graphics.drawable.GradientDrawable")()
    glow.setShape(1)
    glow.setGradientType(1)  # radial
    glow.setGradientRadius(float(_dp(box) / 2))
    glow.setColors(jarray(jint)([with_alpha(color, 96), with_alpha(color, 0)]))
    frame = jclass("android.widget.FrameLayout")(context)
    frame.setBackground(glow)
    frame.addView(view, jclass("android.widget.FrameLayout$LayoutParams")(_dp(size), _dp(size), 17))
    return frame


def player_icon(context, size):
    """The player's sticker (the one the client shows for the plugin), loaded the way its install sheet loads it."""
    image = jclass("org.telegram.ui.Components.BackupImageView")(context)
    image.setRoundRadius(_dp(size // 5))
    try:
        account = jclass("org.telegram.messenger.UserConfig").selectedAccount
        controller = jclass("org.telegram.messenger.MediaDataController").getInstance(account)
        controller.setPlaceholderImageByIndex(image, PLAYER_ICON[0], PLAYER_ICON[1], "150_150")
    except Exception as e:
        _log("player icon: %s" % e)
    return image


def _field(obj, name):
    """A field of obj's class or a class above it, made readable. Not jclass(...).getDeclaredField: a jclass is
    the class's Python face, not a java.lang.Class."""
    cls = obj.getClass()
    while cls is not None:
        try:
            field = cls.getDeclaredField(name)
            field.setAccessible(True)
            return field
        except Exception:
            cls = cls.getSuperclass()
    raise LookupError(name)


# -- the blur behind a sheet

try:
    class _Bitmap(dynamic_proxy(jclass("org.telegram.messenger.Utilities$Callback"))):
        def __init__(self):
            super().__init__()
            self.bitmap = None

        def run(self, bitmap):
            self.bitmap = bitmap
except Exception:  # a client without it: no blur, the plain dim
    _Bitmap = None


class _Frame(dynamic_proxy(jclass("android.view.ViewTreeObserver$OnPreDrawListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onPreDraw(self):
        action = self.action
        if action is not None:
            try:
                action()
            except Exception as e:
                self.action = None
                _log("sheet frame: %s" % e)
        return True


def blur_allowed():
    """Off when the user turned blur off in the client's power saving (Settings > Power saving > Blur) or ours."""
    try:
        from . import power
        if power.blur_cut():
            return False
    except Exception:
        pass
    try:
        lite = jclass("org.telegram.messenger.LiteMode")
        return bool(lite.isEnabled(lite.FLAG_CHAT_BLUR))
    except Exception:
        return True


class Backdrop:
    """The screen as it is now (every window of the app, the player too), blurred, tinted toward the sheet's
    background and dimmed, in a view that lies behind a sheet. Made before the sheet shows, so the sheet is not in
    it. view stays None when blur is off or could not be made: the sheet keeps the client's plain dim then."""

    def __init__(self, context, tint):
        self.view = None
        self.bitmap = None
        self.spot = None
        self.host = None
        self.frame = None
        self.size = None  # (width, height) of what the bitmap shows, when it is the whole window
        if _Bitmap is None or not blur_allowed():
            return
        try:
            done = _Bitmap()
            screen = jclass("org.telegram.messenger.AndroidUtilities")
            window = self.wide_window(context)
            if window is not None:
                screen.makeGlobalBlurBitmap(done, 8.0, 8, window, None)
                self.size = (window.getWidth(), window.getHeight())
            else:
                screen.makeGlobalBlurBitmap(done, 8.0)  # 1/8 of the screen
            bitmap, done.bitmap = done.bitmap, None
            if bitmap is None:
                return
            canvas = jclass("android.graphics.Canvas")(bitmap)
            canvas.drawColor(jint(with_alpha(tint, 96)))  # jint: else drawColor(long), a color with a color space
            canvas.drawColor(jint(with_alpha(BLACK, 64)))
            view = jclass("android.widget.ImageView")(context)
            view.setScaleType(jclass("android.widget.ImageView$ScaleType").MATRIX)
            view.setImageBitmap(bitmap)
            view.setImportantForAccessibility(2)  # no
            self.bitmap, self.view = bitmap, view
        except Exception as e:
            _log("sheet blur: %s" % e)

    @staticmethod
    def wide_window(context):
        """The activity's window while the phone lies: the client's own size of the screen leaves out the strip by the
        camera's cutout, and the blur ended that much before the edge. None in portrait."""
        try:
            activity = jclass("org.telegram.messenger.AndroidUtilities").findActivity(context)
            view = activity.getWindow().getDecorView() if activity is not None else None
            return view if view is not None and view.getWidth() > view.getHeight() > 0 else None
        except Exception as e:
            _log("sheet blur window: %s" % e)
            return None

    def place(self):
        """The blurred screen is 1/8 of it: scale it back and shift it by where the view sits on screen."""
        view = self.view
        if view is None:
            return
        at = jarray(jint)([0, 0])
        view.getLocationOnScreen(at)
        spot = (int(at[0]), int(at[1]))
        if spot == self.spot:
            return
        self.spot = spot
        try:
            if self.size is not None:
                wide, high = self.size
            else:
                screen = jclass("org.telegram.messenger.AndroidUtilities")
                wide = screen.displaySize.x
                high = screen.displaySize.y + screen.statusBarHeight + screen.navigationBarHeight
            across, down = float(wide) / self.bitmap.getWidth(), float(high) / self.bitmap.getHeight()
        except Exception:
            across = down = 8.0
        matrix = jclass("android.graphics.Matrix")()
        matrix.setScale(across, down)
        matrix.postTranslate(float(-spot[0]), float(-spot[1]))
        view.setImageMatrix(matrix)

    def follow(self, host, action):
        """action before every frame of host's window."""
        self.host = host
        self.frame = _Frame(action)
        host.getViewTreeObserver().addOnPreDrawListener(self.frame)

    def under_sheet(self, sheet):
        """Behind a client BottomSheet, under its panel; it shows and goes with the sheet's dim (a swipe down too),
        which it covers."""
        if self.view is None:
            return
        try:
            container = cast(jclass("android.view.ViewGroup"), _field(sheet, "container").get(sheet))
            back = cast(jclass("android.graphics.drawable.Drawable"), _field(sheet, "backDrawable").get(sheet))
            try:
                dim = int(_field(sheet, "dimBehindAlpha").getInt(sheet)) or 51
            except Exception:
                dim = 51
            self.view.setAlpha(0.0)
            container.addView(self.view, 0, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        except Exception as e:
            _log("sheet blur: %s" % e)
            self.view = None
            return
        view = self.view

        def frame():
            view.setAlpha(min(1.0, back.getAlpha() / float(dim)))
            self.place()

        self.follow(container, frame)

    def release(self):
        frame, self.frame = self.frame, None
        if frame is not None:
            frame.action = None
            try:
                observer = self.host.getViewTreeObserver()
                if observer.isAlive():
                    observer.removeOnPreDrawListener(frame)
            except Exception:
                pass
        self.host = None


# -- the card's window

class _Insets(dynamic_proxy(jclass("android.view.View$OnApplyWindowInsetsListener"))):
    """The card's window covers the whole screen: the status bar, the navigation bar and the keyboard become
    padding of the frame the card is centered in, so the card stays clear of them."""

    def __init__(self, target):
        super().__init__()
        self.target = target

    def onApplyWindowInsets(self, view, insets):
        target = self.target
        if target is not None:
            target.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                              insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom())
        return insets


class _Keys(dynamic_proxy(jclass("android.content.DialogInterface$OnKeyListener"))):
    """Back closes the card the way a tap around it does: animated."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def onKey(self, dialog, code, event):
        if code != 4:  # KEYCODE_BACK
            return False
        if event.getAction() == 1 and self.action is not None:
            self.action()
        return True


class _Done(dynamic_proxy(jclass("android.widget.TextView$OnEditorActionListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onEditorAction(self, view, action_id, event):
        if self.action is not None:
            self.action()
        return True


class Palette:
    """The colors a sheet is drawn in: the player's (from the cover) or Telegram's theme. owner: a player screen
    (its color(role)) or the player itself (the sheet's PlayerColors)."""

    def __init__(self, owner=None):
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        color = getattr(owner, "color", None) if owner is not None else None
        if color is None and getattr(owner, "sheet", None) is not None:
            try:
                found = owner.plugin.sheet_fields.get(owner.sheet, "colors")
                color = (lambda role: getattr(found, role)) if found is not None else None
            except Exception as e:
                _log("sheet palette: %s" % e)
        self.own = False
        if color is not None:
            try:
                self.background = int(color("background"))
                self.text = int(color("text"))
                self.accent = int(color("accent"))
                self.own = True
            except Exception as e:
                _log("sheet palette: %s" % e)
        if not self.own:
            self.background = theme_color("key_dialogBackground", -1)
            self.text = theme_color("key_dialogTextBlack", BLACK)
            self.accent = theme_color("key_featuredStickers_addButton", -11097861)
        light = float(ColorUtils.calculateLuminance(self.accent)) > 0.5
        self.on_accent = BLACK if light else -1
        if not self.own:
            self.on_accent = theme_color("key_featuredStickers_buttonText", self.on_accent)
        self.gray = with_alpha(self.text, 150)
        self.soft = with_alpha(self.text, 205)  # long text: the theme's gray is too faint to read
        self.plate = with_alpha(self.text, 14)
        self.edge = with_alpha(self.text, 22)
        self.danger = WARNING_RED
        plugin = _owner_plugin(owner)
        self.m3e = bool(plugin is not None and m3e.has(plugin, "lists"))
        self.pal = None
        if self.m3e:
            raw = _owner_raw_colors(owner)
            if raw is None:
                raw = {"background": self.background, "text": self.text, "accent": self.accent}
            pal = m3e.tonal_palette(raw)
            self.pal = pal
            self.background = pal["surface_high"]
            self.text = pal["on_surface"]
            self.accent = pal["primary"]
            self.on_accent = pal["on_primary"]
            self.gray = pal["on_surface_var"]
            self.soft = pal["on_surface_var"]
            self.plate = pal["surface_mid"]
            self.edge = 0
            self.primary_container = pal["primary_container"]
            self.on_primary_container = pal["on_primary_container"]
            self.secondary_container = pal["secondary_container"]
            self.on_secondary_container = pal["on_secondary_container"]
            self.surface_highest = pal["surface_highest"]


class Sheet:
    """Built top to bottom: icon, title, text, plate, view, buttons; then show(). Every button closes the sheet
    before its action, unless close=False. on_close runs once, however the sheet goes (a button, a swipe, back).
    center: a card in the middle of the screen, its buttons side by side, instead of a panel from the bottom."""

    def __init__(self, context, owner=None, focus=False, on_close=None, center=False, bare=False):
        self.context = context
        self.bare = bare  # center only: no card of its own, what is in it floats over the blur (the song's card)
        self.plugin = _owner_plugin(owner)
        self.colors = Palette(owner)
        self.m3e = self.colors.m3e
        self._morph_views = []
        self.focus = focus  # a field in it: the keyboard may open
        self.on_close = on_close
        self.center = center
        self.sheet = None
        self.card = None
        self.veil = None
        self.root = None
        self.keys = None
        self.backdrop = None
        self.badge = None  # the icon: it pops in
        self.closing = False
        self.close_end = None
        self.listeners = []
        self.timers = []
        self.bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        LinearLayout = jclass("android.widget.LinearLayout")
        self.column = LinearLayout(context)
        self.column.setOrientation(1)
        self.column.setGravity(1)
        self.buttons = LinearLayout(context)
        if center:
            self.column.setPadding(_dp(22), _dp(26), _dp(22), _dp(10))
            self.buttons.setOrientation(0)
            self.buttons.setPadding(_dp(16), _dp(10), _dp(16), _dp(18))
        else:
            self.column.setPadding(_dp(20), _dp(14), _dp(20), _dp(14))
            self.buttons.setOrientation(1)
            self.buttons.setPadding(_dp(20), _dp(4), _dp(20), _dp(16))

    # -- pieces

    def label(self, size, color, bold=False, center=False):
        view = jclass("android.widget.TextView")(self.context)
        view.setTextSize(2, float(size))
        view.setTextColor(color)
        if bold:
            view.setTypeface(self.bold)
        if center:
            view.setGravity(17)
        return view

    def params(self, width, height, top=0):
        at = jclass("android.widget.LinearLayout$LayoutParams")(width, height)
        at.topMargin = _dp(top)
        return at

    def click(self, view, action):
        view.setOnClickListener(OnClickListener(lambda _: action()))
        self.listeners.append(view)

    def icon(self, names=None, danger=False, player=False):
        """A client icon in a soft halo of the accent (red for danger), or the player's own sticker."""
        if player:
            self.badge = player_icon(self.context, 80)
            self.column.addView(self.badge, self.params(_dp(80), _dp(80)))
            return self
        if self.m3e:
            tint = self.colors.danger if danger else self.colors.on_primary_container
            bg_color = with_alpha(self.colors.danger, 36) if danger else self.colors.primary_container
        else:
            tint = self.colors.danger if danger else self.colors.accent
        image = jclass("android.widget.ImageView")(self.context)
        icon = drawable(self.context, names)
        if icon is not None:
            icon.setTint(tint)
            image.setImageDrawable(icon)
        image.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        image.setScaleX(1.6)
        image.setScaleY(1.6)
        circle = jclass("android.widget.FrameLayout")(self.context)
        if self.m3e:
            circle.setBackground(rounded(bg_color, _dp(36)))
        else:
            circle.setBackground(shaded((with_alpha(tint, 84), with_alpha(tint, 22)), oval=True))
        circle.addView(image, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        self.badge = circle
        self.column.addView(circle, self.params(_dp(72), _dp(72)))
        return self

    def title(self, text):
        view = self.label(21, self.colors.text, bold=True, center=True)
        view.setText(text)
        self.column.addView(view, self.params(-1, -2, top=16 if self.column.getChildCount() else 6))
        return self

    def text(self, text, top=6):
        """A short line under the title, centered."""
        view = self.label(15, self.colors.soft, center=True)
        view.setText(text)
        view.setLineSpacing(float(_dp(2)), 1.0)
        self.column.addView(view, self.params(-1, -2, top=top))
        return self

    def plate(self, text, top=14):
        """Long text: on a soft plate, read left to right."""
        view = self.label(14, self.colors.soft)
        view.setText(text)
        view.setLineSpacing(float(_dp(3)), 1.0)
        view.setPadding(_dp(16), _dp(14), _dp(16), _dp(14))
        if self.m3e:
            view.setBackground(rounded(self.colors.plate, _dp(20)))
        else:
            view.setBackground(rounded(self.colors.plate, _dp(18), _dp(1), self.colors.edge))
        self.column.addView(view, self.params(-1, -2, top=top))
        return self

    def view(self, view, top=14):
        self.column.addView(view, self.params(-1, -2, top=top))
        return self

    def button(self, text, action=None, kind="primary", wait=0, close=True):
        """kind: primary (filled accent), danger (filled red), tonal (soft accent). wait: seconds before it works,
        counted on the button: time to read what it does."""
        colors = self.colors
        filled = kind in ("primary", "danger")
        fill = colors.danger if kind == "danger" else colors.accent
        from .looks import current as look_now
        if self.m3e:
            if kind == "danger":
                bg, ink = colors.danger, -1
            elif kind == "primary":
                bg, ink = colors.primary_container, colors.on_primary_container
            else:
                bg, ink = colors.secondary_container, colors.on_secondary_container
            view = self.label(14, ink, bold=True, center=True)
            view.setText(text)
            view.setSingleLine(True)
            view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            view.setPadding(_dp(16), 0, _dp(16), 0)
            attach = sculpt_method("sculpt.M3eControls", "attachPressMorph")
            if attach is not None:
                try:
                    m3e.apply_java(self.plugin)
                    attach.invoke(None, view, JInteger(24), JInteger(14), JInteger(24),
                                  JInteger(int(bg)), JInteger(int(bg)), JBoolean(False))
                    self._morph_views.append(view)
                except Exception:
                    pressable(view, bg, _dp(24), with_alpha(ink, 48), shine=False, outline=0)
            else:
                pressable(view, bg, _dp(24), with_alpha(ink, 48), shine=False, outline=0)
        elif look_now().button_mark:  # Succubus: spaced capitals on a plate of glass, the way on tinted
            from .library_ui import glass_button, mark_words
            ink = colors.text if filled else with_alpha(colors.text, 170)
            view = self.label(13, ink, bold=True, center=True)
            view.setText(text)
            view.setSingleLine(True)
            view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            mark_words(view)  # after setSingleLine, which would drop the capitals
            view.setPadding(_dp(12), 0, _dp(12), 0)
            view.setBackground(glass_button(fill, colors.text, filled))
            springy(view)
        else:
            ink = (-1 if kind == "danger" else colors.on_accent) if filled else colors.accent
            view = self.label(15, ink, bold=True, center=True)
            view.setText(text)
            view.setSingleLine(True)
            view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            view.setPadding(_dp(12), 0, _dp(12), 0)
            pressable(view, fill if filled else with_alpha(fill, 30), _dp(16), with_alpha(ink, 60), shine=filled)

        def pressed():
            if close:
                self.close()
            if action is not None:
                action()

        self.click(view, pressed)
        if self.center:  # side by side: the way on on the right, the way back on the left
            at = jclass("android.widget.LinearLayout$LayoutParams")(0, _dp(48), 1.0)
            at.leftMargin = at.rightMargin = _dp(4)
            self.buttons.addView(view, 0, at)
        else:
            top = 8 if self.buttons.getChildCount() else 0
            btn_h = 48 if self.m3e else (50 if filled else 46)
            self.buttons.addView(view, self.params(-1, _dp(btn_h), top=top))
        if wait > 0:
            self.count_down(view, text, wait)
        return self

    def count_down(self, view, text, left):
        if self.timers is None:  # closed
            return
        if left <= 0:
            view.setEnabled(True)
            view.setAlpha(1.0)
            view.setText(text)
            return
        view.setEnabled(False)
        view.setAlpha(0.45)
        view.setText("%s (%d)" % (text, left))
        run_on_ui_thread(lambda: self.count_down(view, text, left - 1), 1000)

    # -- the sheet

    def build(self):
        LinearLayout = jclass("android.widget.LinearLayout")
        page = LinearLayout(self.context)
        page.setOrientation(1)
        if not self.center:  # the grip: the panel can be pulled down
            grip = jclass("android.view.View")(self.context)
            grip_color = with_alpha(self.colors.gray, 102) if self.m3e else with_alpha(self.colors.text, 46)
            grip.setBackground(rounded(grip_color, _dp(2)))
            at = jclass("android.widget.LinearLayout$LayoutParams")(_dp(36), _dp(4))
            at.gravity = 1
            at.topMargin = _dp(12 if self.m3e else 10)
            page.addView(grip, at)
        scroll = jclass("android.widget.ScrollView")(self.context)
        scroll.setVerticalScrollBarEnabled(False)
        soft_edges(scroll)
        scroll.addView(self.column)
        at = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        at.weight = 1.0
        page.addView(scroll, at)
        if self.buttons.getChildCount():
            page.addView(self.buttons, self.params(-1, -2))  # outside the scroll: always in reach
        return page, scroll

    def show(self):
        if self.m3e:
            m3e.apply_java(self.plugin)
        self.backdrop = Backdrop(self.context, self.colors.background)  # before the sheet: not in it
        if self.center:
            self.show_card()
        else:
            self.show_panel()
        self.enter()
        return self

    def show_panel(self):
        from . import landscape
        sheet = jclass("org.telegram.ui.ActionBar.BottomSheet")(self.context, self.focus)
        page, scroll = self.build()
        metrics = self.context.getResources().getDisplayMetrics()
        if landscape.lying(metrics):
            # a panel of at most 480 dp in the middle instead of one stretched across the lying screen
            width = landscape.sheet_width(int(metrics.widthPixels), margin_dp=16.0, dp=_dp)
            if self.m3e:
                r32 = float(_dp(32))
                page.setBackground(rounded_corners(self.colors.background, r32, r32, r32, r32))
            else:
                page.setBackground(rounded(self.colors.background, _dp(24), _dp(1), self.colors.edge))
            page.setClickable(True)
            wrap = jclass("android.widget.FrameLayout")(self.context)
            at = jclass("android.widget.FrameLayout$LayoutParams")(width, -2, 1)
            at.bottomMargin = _dp(8)
            wrap.addView(page, at)
            self.click(wrap, self.close)
            sheet.setCustomView(wrap)
            try:
                sheet.setBackgroundColor(0)
                sheet.fixNavigationBar(0)
            except Exception as e:
                _log("sheet colors: %s" % e)
        elif self.m3e:
            r32 = float(_dp(32))
            page.setBackground(rounded_corners(self.colors.background, r32, r32, 0.0, 0.0))
            page.setClickable(True)
            sheet.setCustomView(page)
            try:
                sheet.setApplyTopPadding(False)
            except Exception:
                pass
            try:
                sheet.setBackgroundColor(0)
                sheet.fixNavigationBar(self.colors.background)
            except Exception as e:
                _log("sheet colors: %s" % e)
            try:
                cv = _field(sheet, "containerView").get(sheet)
                if cv is not None:
                    cv.setBackground(rounded_corners(self.colors.background, r32, r32, 0.0, 0.0))
            except Exception:
                pass
        else:
            sheet.setCustomView(page)
            if self.colors.own:
                try:
                    sheet.setBackgroundColor(self.colors.background)
                    sheet.fixNavigationBar(self.colors.background)
                except Exception as e:
                    _log("sheet colors: %s" % e)
        try:  # the sheet's drag gives way to the scroll of a long text
            _field(sheet, "nestedScrollChild").set(sheet, scroll)
        except Exception:
            pass
        from .rows import SheetClosed
        sheet.setOnDismissListener(SheetClosed(self.closed))
        self.sheet = sheet
        sheet.show()
        self.backdrop.under_sheet(sheet)

    def show_card(self):
        context = self.context
        FrameLayout = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        root = FrameLayout(context)
        veil = self.backdrop.view
        if veil is None:
            veil = jclass("android.view.View")(context)
            veil.setBackgroundColor(with_alpha(BLACK, 120))
        root.addView(veil, Params(-1, -1))
        frame = FrameLayout(context)
        root.addView(frame, Params(-1, -1))
        page, _ = self.build()
        if not self.bare:
            if self.m3e:
                page.setBackground(rounded(self.colors.background, _dp(28)))
            else:
                page.setBackground(rounded(self.colors.background, _dp(28), _dp(1), self.colors.edge))
            page.setElevation(float(_dp(16)))
            page.setClickable(True)  # a tap on the card stays on it
        from . import landscape
        width = landscape.sheet_width(int(context.getResources().getDisplayMetrics().widthPixels),
                                      margin_dp=20.0, cap_dp=400.0, dp=_dp)
        # bare: the whole width, so what floats in it (a turned, leaning card) is never cut at the sides
        card_at = Params(-1 if self.bare else width, -2, 17)
        if landscape.lying(context.getResources().getDisplayMetrics()):
            card_at.topMargin = card_at.bottomMargin = _dp(12)  # a tall card there reaches both edges
        frame.addView(page, card_at)
        self.click(frame, self.close)  # a tap around the card closes it
        root.setOnApplyWindowInsetsListener(_Insets(frame))
        dialog = jclass("android.app.Dialog")(context, TRANSLUCENT)
        dialog.setContentView(root)
        window = dialog.getWindow()
        window.setBackgroundDrawable(jclass("android.graphics.drawable.ColorDrawable")(0))
        window.setLayout(-1, -1)
        window.clearFlags(2)  # FLAG_DIM_BEHIND: the veil dims
        window.addFlags(0x100 | 0x10000 | -0x80000000)  # LAYOUT_IN_SCREEN, LAYOUT_INSET_DECOR, DRAWS_SYSTEM_BAR_BACKGROUNDS
        window.setStatusBarColor(0)
        window.setNavigationBarColor(0)
        window.setSoftInputMode(16)  # ADJUST_RESIZE: the keyboard comes as an inset, the card moves above it
        window.setWindowAnimations(0)
        window.getDecorView().setSystemUiVisibility(0x400 | 0x200 | 0x100)  # under the status and navigation bars
        from .rows import SheetClosed
        dialog.setOnDismissListener(SheetClosed(self.closed))
        self.keys = _Keys(self.close)
        dialog.setOnKeyListener(self.keys)
        self.sheet, self.card, self.veil, self.root = dialog, page, veil, root
        dialog.show()
        veil.setAlpha(0.0)
        page.setAlpha(0.0)
        page.setScaleX(0.9)
        page.setScaleY(0.9)
        if self.m3e:
            m3e.move(veil)
            m3e.move(page)
        else:
            veil.animate().alpha(1.0).setDuration(220).start()
            page.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(340) \
                .setInterpolator(jclass("android.view.animation.OvershootInterpolator")(1.1)).start()
        if self.backdrop.view is not None:
            self.backdrop.follow(veil, self.backdrop.place)

    def enter(self):
        """The content comes a beat after the sheet: each piece rises a little and shows, one after another; the
        icon pops."""
        if self.m3e:
            # One transition for the whole column, including long lists. The native sheet owns its drag.
            if not self.center:
                self.column.setAlpha(0.0)
                self.column.setTranslationY(float(_dp(14)))
                m3e.move(self.column)
            if self.badge is not None:
                self.badge.setScaleX(0.55)
                self.badge.setScaleY(0.55)
                m3e.move(self.badge, fast=True)
            return
        Decelerate = jclass("android.view.animation.DecelerateInterpolator")
        Overshoot = jclass("android.view.animation.OvershootInterpolator")
        start = 70 if self.center else 120
        for index in range(self.column.getChildCount()):
            child = self.column.getChildAt(index)
            child.setAlpha(0.0)
            move = child.animate().alpha(1.0).setStartDelay(start + 45 * index)
            if child == self.badge:
                child.setScaleX(0.55)
                child.setScaleY(0.55)
                move.scaleX(1.0).scaleY(1.0).setDuration(520).setInterpolator(Overshoot(2.2))
            else:
                child.setTranslationY(float(_dp(14)))
                move.translationY(0.0).setDuration(380).setInterpolator(Decelerate(2.0))
            move.start()

    def closed(self):
        self.timers = None
        if self.m3e:
            for view in (self.column, self.badge, self.card, self.veil):
                m3e.stop_motion(view)
            self.close_end = None
        for view in self.listeners:
            view.setOnClickListener(None)  # the listeners hold this sheet: let both go
        self.listeners = []
        if self._morph_views:
            rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
            if rel is not None:
                for view in self._morph_views:
                    try:
                        rel.invoke(None, view)
                    except Exception:
                        pass
            self._morph_views = []
        if self.backdrop is not None:
            self.backdrop.release()
        if self.keys is not None:
            self.keys.action = None
        if self.root is not None:
            self.root.setOnApplyWindowInsetsListener(None)
        self.sheet = self.card = self.veil = self.root = self.keys = None
        action, self.on_close = self.on_close, None
        if action is not None:
            action()

    def close(self):
        sheet = self.sheet
        if sheet is None or self.closing:
            return
        self.closing = True
        if not self.center:
            sheet.dismiss()  # the dismiss listener runs closed()
            return
        try:
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.card)
        except Exception:
            pass

        def gone():
            if self.sheet is sheet:
                try:
                    sheet.dismiss()
                except Exception as e:
                    _log("card close: %s" % e)

        if self.m3e:
            from .library_ui import Run
            self.close_end = Run(gone)
            m3e.move(self.card, scale=0.94, alpha=0.0)
            m3e.move(self.veil, alpha=0.0, done=self.close_end)
            return
        Accelerate = jclass("android.view.animation.AccelerateInterpolator")
        self.card.animate().alpha(0.0).scaleX(0.94).scaleY(0.94).setStartDelay(0).setDuration(160) \
            .setInterpolator(Accelerate()).start()
        self.veil.animate().alpha(0.0).setStartDelay(0).setDuration(180).start()

        run_on_ui_thread(gone, 180)


def confirm(context, title, text, button, action, owner=None, icons=None, danger=False, wait=0,
            cancel=None, long_text=False, center=False):
    """A question with one way on and one way back. danger: the way on is red (deletes, forgets, untested builds)."""
    sheet = Sheet(context, owner, center=center)
    if icons:
        sheet.icon(icons, danger=danger)
    sheet.title(title)
    if text:
        (sheet.plate if long_text else sheet.text)(text)
    sheet.button(button, action, kind="danger" if danger else "primary", wait=wait)
    sheet.button(cancel or tr("Отмена"), None, kind="tonal")
    return sheet.show()


def field_plate(colors):
    """A field's plate: soft, with a thin accent border while it has the cursor (tonal-only in M3E)."""
    states = jclass("android.graphics.drawable.StateListDrawable")()
    if getattr(colors, "m3e", False):
        states.addState(jarray(jint)([FOCUSED]), rounded(colors.surface_highest, _dp(16)))
        states.addState(jarray(jint)([]), rounded(colors.plate, _dp(16)))
        return states
    states.addState(jarray(jint)([FOCUSED]), rounded(colors.plate, _dp(16), _dp(2), with_alpha(colors.accent, 200)))
    states.addState(jarray(jint)([]), rounded(colors.plate, _dp(16), _dp(1), colors.edge))
    return states


def ask_text(context, title, value, button, done, owner=None, hint="", icons=None, text=None, empty=None,
             max_length=0, center=True, steps=None, check=None):
    """One line to type, on a card in the middle of the screen: done(text) gets it stripped. empty: what to say when
    nothing is typed (the card stays). steps: (label, change) pairs, a row of small buttons under the line, each
    change(text) gives the new text ("−0,1", "+0,5" for a number); with them the keyboard waits for a tap on the line
    (0.76.9). check: callable(text) returning an error string to show under the field while keeping the card open."""
    sheet = Sheet(context, owner, focus=True, center=center)
    if icons:
        sheet.icon(icons)
    sheet.title(title)
    if text:
        sheet.text(text)
    colors = sheet.colors
    field = jclass("org.telegram.ui.Components.EditTextBoldCursor")(context)
    field.setTextSize(2, 17.0)
    field.setSingleLine(True)
    field.setText(value or "")
    field.setHint(hint or "")
    field.setContentDescription(hint or title)
    field.setImeOptions(6)  # IME_ACTION_DONE: the keyboard's Done is the button
    if max_length:
        limit = jclass("android.text.InputFilter$LengthFilter")(max_length)
        field.setFilters(jarray(jclass("android.text.InputFilter"))([limit]))
    field.setTextColor(colors.text)
    field.setHintTextColor(colors.gray)
    try:
        field.setCursorColor(colors.accent)
        field.setCursorWidth(1.5)
    except Exception:
        pass
    field.setPadding(_dp(16), _dp(14), _dp(16), _dp(14))
    field.setBackground(field_plate(colors))
    field.setSelection(field.length())
    sheet.view(field, top=18)
    if steps:
        LinearLayout = jclass("android.widget.LinearLayout")
        row = LinearLayout(context)
        row.setOrientation(0)

        def stepped(change):
            try:
                field.setText(change(str(field.getText())))
                field.setSelection(field.length())
            except Exception:
                pass

        for index, (label, change) in enumerate(steps):
            if sheet.m3e:
                step = sheet.label(14, colors.on_secondary_container, bold=True, center=True)
                step.setText(label)
                step.setSingleLine(True)
                pressable(step, colors.secondary_container, _dp(20), with_alpha(colors.on_secondary_container, 48),
                          shine=False, outline=0)
            else:
                step = sheet.label(14, colors.accent, bold=True, center=True)
                step.setText(label)
                step.setSingleLine(True)
                pressable(step, with_alpha(colors.accent, 30), _dp(14), with_alpha(colors.accent, 60))
            sheet.click(step, lambda change=change: stepped(change))
            at = jclass("android.widget.LinearLayout$LayoutParams")(0, _dp(40), 1.0)
            at.leftMargin = _dp(3) if index else 0
            at.rightMargin = _dp(3) if index < len(steps) - 1 else 0
            row.addView(step, at)
        sheet.view(row, top=10)

    error_view = None
    if check is not None:
        error_view = sheet.label(13, colors.danger, center=True)
        error_view.setVisibility(8)  # shown only when check/empty rejects what was typed
        sheet.view(error_view, top=8)

    def show_error(message):
        if error_view is not None:
            error_view.setText(message)
            error_view.setVisibility(0)
        else:
            jclass("android.widget.Toast").makeText(context, message, 0).show()

    def confirmed():
        typed = str(field.getText()).strip()
        if not typed and empty:
            show_error(empty)
            return
        if check is not None:
            problem = check(typed)
            if problem:
                show_error(problem)
                return
        field.setOnEditorActionListener(None)
        sheet.close()
        done(typed)

    field.setOnEditorActionListener(_Done(confirmed))
    sheet.button(button, confirmed, close=False)
    sheet.button(tr("Отмена"), None, kind="tonal")
    sheet.show()

    def focus():
        if sheet.sheet is None:
            return
        field.requestFocus()
        jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(field)

    if not steps:
        run_on_ui_thread(focus, 220)
    return sheet


def pick(context, title, options, current, chosen, owner=None, text=None, icons=None):
    """One of a few: options are (title, subtitle) pairs; the current one is marked, a tap picks and closes."""
    sheet = Sheet(context, owner)
    if icons:
        sheet.icon(icons)
    sheet.title(title)
    if text:
        sheet.text(text)
    colors = sheet.colors
    LinearLayout = jclass("android.widget.LinearLayout")
    column = LinearLayout(context)
    column.setOrientation(1)
    count = len(options)
    attach_morph = sculpt_method("sculpt.M3eControls", "attachRowMorph") if sheet.m3e else None
    for index, (name, subtitle) in enumerate(options):
        mine = index == current
        row = LinearLayout(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(16), _dp(13), _dp(14), _dp(13))
        texts = LinearLayout(context)
        texts.setOrientation(1)
        if sheet.m3e:
            head_c = colors.on_primary_container if mine else colors.text
            sub_c = with_alpha(colors.on_primary_container, 204) if mine else colors.gray
        else:
            head_c = colors.accent if mine else colors.text
            sub_c = colors.gray
        head = sheet.label(16, head_c, bold=mine)
        head.setText(name)
        texts.addView(head)
        if subtitle:
            line = sheet.label(13, sub_c)
            line.setText(subtitle)
            line.setPadding(0, _dp(2), 0, 0)
            texts.addView(line)
        row.addView(texts, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        mark = jclass("android.widget.ImageView")(context)
        check = drawable(context, ("msg_check", "checkbig"))
        if check is not None and mine:
            check.setTint(colors.on_primary_container if sheet.m3e else colors.accent)
            mark.setImageDrawable(check)
        row.addView(mark, jclass("android.widget.LinearLayout$LayoutParams")(_dp(24), _dp(24)))
        if sheet.m3e:
            if mine:
                top_r, bot_r = 20, 20
                top_m = 4 if index else 0
                bot_m = 4 if index < count - 1 else 0
            else:
                is_first = (index == 0) or (index - 1 == current)
                is_last = (index == count - 1) or (index + 1 == current)
                top_r = 20 if is_first else 4
                bot_r = 20 if is_last else 4
                top_m = 0 if (index == 0 or index - 1 == current) else 2
                bot_m = 0
            if attach_morph is not None:
                try:
                    m3e.apply_java(sheet.plugin)
                    attach_morph.invoke(
                        None, row,
                        JInteger(top_r), JInteger(bot_r), JInteger(16), JInteger(20),
                        JInteger(int(colors.plate)), JInteger(int(colors.primary_container)), JBoolean(mine),
                    )
                    sheet._morph_views.append(row)
                except Exception:
                    row.setBackground(rounded_corners(colors.primary_container if mine else colors.plate,
                                                      _dp(top_r), _dp(top_r), _dp(bot_r), _dp(bot_r)))
            else:
                row.setBackground(rounded_corners(colors.primary_container if mine else colors.plate,
                                                  _dp(top_r), _dp(top_r), _dp(bot_r), _dp(bot_r)))
            sheet.click(row, lambda i=index: (sheet.close(), chosen(i)))
            lp = sheet.params(-1, -2, top=top_m)
            lp.bottomMargin = _dp(bot_m)
            column.addView(row, lp)
        else:
            pressable(row, with_alpha(colors.accent, 26) if mine else colors.plate, _dp(16), with_alpha(colors.text, 40),
                      outline=with_alpha(colors.accent, 140) if mine else 0)
            sheet.click(row, lambda i=index: (sheet.close(), chosen(i)))
            column.addView(row, sheet.params(-1, -2, top=8 if index else 0))
    sheet.view(column, top=18)
    sheet.button(tr("Закрыть"), None, kind="tonal")
    return sheet.show()
