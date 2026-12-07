# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The player's own sheets, in place of the client's plain AlertDialog: a big icon in a soft circle, a title, the text
(long text in a plate), any view (a field, a list) and wide buttons at the bottom.

Opened from a player screen (owner given) they take the player's colors, the ones of the cover; opened over the chats
they take Telegram's theme. Modules get this file through player.part("sheets").

    confirm(context, title, text, button, action, owner=owner, icons=("msg_delete",), danger=True)
    ask_text(context, title, value, button, done, owner=owner, hint=tr("Название"))
    pick(context, title, options, current, chosen, owner=owner, text=hint)
"""

from android_utils import OnClickListener, run_on_ui_thread
from java import jclass

from .common import _dp, _log
from .i18n import tr

PLAYER_ICON = ("MeruTheSuccubus7", 44)  # metainfo.yml: icon
WARNING_RED = 0xFFE53935 - (1 << 32)  # not the theme's red: some themes make it purple, and danger must look like it


def theme_color(name, fallback):
    try:
        theme = jclass("org.telegram.ui.ActionBar.Theme")
        return int(theme.getColor(getattr(theme, name)))
    except Exception:
        return fallback


def rounded(color, radius):
    plate = jclass("android.graphics.drawable.GradientDrawable")()
    plate.setColor(color)
    plate.setCornerRadius(float(radius))
    return plate


def with_alpha(color, alpha):
    return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(color, alpha)


def pressable(view, color, radius, ripple):
    """A rounded plate that answers a touch with a ripple."""
    mask = rounded(-1, radius)
    states = jclass("android.content.res.ColorStateList").valueOf(ripple)
    view.setBackground(jclass("android.graphics.drawable.RippleDrawable")(states, rounded(color, radius), mask))


def drawable(context, names):
    """The first of the client's icons that exists, by name ("msg_delete"): names differ between versions."""
    resources = context.getResources()
    package = context.getPackageName()
    for name in names or ():
        ident = resources.getIdentifier(name, "drawable", package)
        if ident:
            return context.getDrawable(ident).mutate()
    return None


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
            self.text = theme_color("key_dialogTextBlack", -16777216)
            self.accent = theme_color("key_featuredStickers_addButton", -11097861)
        light = float(ColorUtils.calculateLuminance(self.accent)) > 0.5
        self.on_accent = -16777216 if light else -1
        if not self.own:
            self.on_accent = theme_color("key_featuredStickers_buttonText", self.on_accent)
        self.gray = with_alpha(self.text, 150)
        self.soft = with_alpha(self.text, 205)  # long text: the theme's gray is too faint to read
        self.plate = with_alpha(self.text, 14)
        self.danger = WARNING_RED


class Sheet:
    """Built top to bottom: icon, title, text, plate, view, buttons; then show(). Every button closes the sheet
    before its action, unless close=False. on_close runs once, however the sheet goes (a button, a swipe, back)."""

    def __init__(self, context, owner=None, focus=False, on_close=None):
        self.context = context
        self.colors = Palette(owner)
        self.focus = focus  # a field in it: the keyboard may open
        self.on_close = on_close
        self.sheet = None
        self.listeners = []
        self.timers = []
        self.bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        LinearLayout = jclass("android.widget.LinearLayout")
        self.column = LinearLayout(context)
        self.column.setOrientation(1)
        self.column.setGravity(1)
        self.column.setPadding(_dp(20), _dp(22), _dp(20), _dp(14))
        self.buttons = LinearLayout(context)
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
        """A client icon in a soft circle of the accent (red for danger), or the player's own sticker."""
        if player:
            self.column.addView(player_icon(self.context, 76), self.params(_dp(76), _dp(76)))
            return self
        tint = self.colors.danger if danger else self.colors.accent
        image = jclass("android.widget.ImageView")(self.context)
        icon = drawable(self.context, names)
        if icon is not None:
            icon.setTint(tint)
            image.setImageDrawable(icon)
        image.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        image.setScaleX(1.5)
        image.setScaleY(1.5)
        circle = jclass("android.widget.FrameLayout")(self.context)
        circle.setBackground(rounded(with_alpha(tint, 38), _dp(34)))
        circle.addView(image, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        self.column.addView(circle, self.params(_dp(68), _dp(68)))
        return self

    def title(self, text):
        view = self.label(20, self.colors.text, bold=True, center=True)
        view.setText(text)
        self.column.addView(view, self.params(-1, -2, top=14 if self.column.getChildCount() else 0))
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
        view.setPadding(_dp(14), _dp(12), _dp(14), _dp(12))
        view.setBackground(rounded(self.colors.plate, _dp(14)))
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
        ink = (-1 if kind == "danger" else colors.on_accent) if filled else colors.accent
        view = self.label(15, ink, bold=True, center=True)
        view.setText(text)
        view.setSingleLine(True)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        view.setPadding(_dp(12), 0, _dp(12), 0)
        pressable(view, fill if filled else with_alpha(fill, 30), _dp(14), with_alpha(ink, 60))

        def pressed():
            if close:
                self.close()
            if action is not None:
                action()

        self.click(view, pressed)
        top = 8 if self.buttons.getChildCount() else 0
        self.buttons.addView(view, self.params(-1, _dp(50 if filled else 46), top=top))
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
        scroll = jclass("android.widget.ScrollView")(self.context)
        scroll.setVerticalScrollBarEnabled(False)
        scroll.setOverScrollMode(2)
        scroll.addView(self.column)
        at = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        at.weight = 1.0
        page.addView(scroll, at)
        if self.buttons.getChildCount():
            page.addView(self.buttons, self.params(-1, -2))  # outside the scroll: always in reach
        return page, scroll

    def show(self):
        sheet = jclass("org.telegram.ui.ActionBar.BottomSheet")(self.context, self.focus)
        page, scroll = self.build()
        sheet.setCustomView(page)
        if self.colors.own:
            try:
                sheet.setBackgroundColor(self.colors.background)
                sheet.fixNavigationBar(self.colors.background)
            except Exception as e:
                _log("sheet colors: %s" % e)
        try:  # the sheet's drag gives way to the scroll of a long text
            field = jclass("org.telegram.ui.ActionBar.BottomSheet").getDeclaredField("nestedScrollChild")
            field.setAccessible(True)
            field.set(sheet, scroll)
        except Exception:
            pass
        from .rows import SheetClosed
        sheet.setOnDismissListener(SheetClosed(self.closed))
        self.sheet = sheet
        sheet.show()
        return self

    def closed(self):
        self.timers = None
        for view in self.listeners:
            view.setOnClickListener(None)  # the listeners hold this sheet: let both go
        self.listeners = []
        self.sheet = None
        action, self.on_close = self.on_close, None
        if action is not None:
            action()

    def close(self):
        sheet = self.sheet
        if sheet is not None:
            sheet.dismiss()  # the dismiss listener runs closed()


def confirm(context, title, text, button, action, owner=None, icons=None, danger=False, wait=0,
            cancel=None, long_text=False):
    """A question with one way on and one way back. danger: the way on is red (deletes, forgets, untested builds)."""
    sheet = Sheet(context, owner)
    if icons:
        sheet.icon(icons, danger=danger)
    sheet.title(title)
    if text:
        (sheet.plate if long_text else sheet.text)(text)
    sheet.button(button, action, kind="danger" if danger else "primary", wait=wait)
    sheet.button(cancel or tr("Отмена"), None, kind="tonal")
    return sheet.show()


def ask_text(context, title, value, button, done, owner=None, hint="", icons=None, text=None, empty=None,
             max_length=0):
    """One line to type: done(text) gets it stripped. empty: what to say when nothing is typed (the sheet stays)."""
    sheet = Sheet(context, owner, focus=True)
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
    if max_length:
        from java import jarray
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
    field.setBackground(rounded(colors.plate, _dp(14)))
    field.setSelection(field.length())
    sheet.view(field, top=16)

    def confirmed():
        typed = str(field.getText()).strip()
        if not typed and empty:
            jclass("android.widget.Toast").makeText(context, empty, 0).show()
            return
        sheet.close()
        done(typed)

    sheet.button(button, confirmed, close=False)
    sheet.button(tr("Отмена"), None, kind="tonal")
    sheet.show()

    def focus():
        field.requestFocus()
        jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(field)

    run_on_ui_thread(focus, 250)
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
    for index, (name, subtitle) in enumerate(options):
        row = LinearLayout(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(14), _dp(12), _dp(12), _dp(12))
        texts = LinearLayout(context)
        texts.setOrientation(1)
        head = sheet.label(16, colors.accent if index == current else colors.text, bold=index == current)
        head.setText(name)
        texts.addView(head)
        if subtitle:
            line = sheet.label(13, colors.gray)
            line.setText(subtitle)
            line.setPadding(0, _dp(2), 0, 0)
            texts.addView(line)
        row.addView(texts, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        mark = jclass("android.widget.ImageView")(context)
        check = drawable(context, ("msg_check", "checkbig"))
        if check is not None and index == current:
            check.setTint(colors.accent)
            mark.setImageDrawable(check)
        row.addView(mark, jclass("android.widget.LinearLayout$LayoutParams")(_dp(24), _dp(24)))
        pressable(row, with_alpha(colors.accent, 26) if index == current else colors.plate, _dp(14),
                  with_alpha(colors.text, 40))
        sheet.click(row, lambda i=index: (sheet.close(), chosen(i)))
        column.addView(row, sheet.params(-1, -2, top=8 if index else 0))
    sheet.view(column, top=16)
    sheet.button(tr("Закрыть"), None, kind="tonal")
    return sheet.show()
