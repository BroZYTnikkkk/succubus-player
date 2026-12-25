# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The sheet that offers an update, and the one that says what is new after it (sculpt/updater.py).

Drawn in the colors of Telegram's theme, not the player's: it opens over the chats too. The player's icon is the
sticker the client shows for the plugin (metainfo.yml: icon), loaded the way its install sheet loads it.
"""

from android_utils import OnClickListener
from java import jclass

from .common import _dp
from .i18n import tr
from .sheets import player_icon, pressable as _pressable, rounded as _rounded, theme_color as _theme
from .sheets import with_alpha as _with_alpha

NOTES_FOLDED = 4  # lines of the notes shown before "What's new" opens them


def _size_text(size):
    if size <= 0:
        return ""
    if size < 1024 * 1024:
        return tr("%d КБ") % max(1, size // 1024)
    return tr("%.1f МБ") % (size / 1048576.0)


class UpdateSheet:
    """Icon, name, from → to with the channel and the size, the notes folded, then Update / Later / Skip.

    Without on_update it is the "What's new" sheet after an update: the notes open and one button closes it.
    mode: "update" (the check found it), or a version picked in the archive (updater.offer_version): "newer",
    "reinstall", "rollback"; those have Close in place of Later / Skip."""

    MODES = {"update": (tr("Доступно обновление"), tr("Обновить")),
             "newer": (tr("Новее установленной"), tr("Установить")),
             "reinstall": (tr("Эта версия уже установлена"), tr("Переустановить")),
             "rollback": (tr("Старая версия: откат"), tr("Откатиться"))}

    def __init__(self, context, version, notes, current=None, kind="", size=0,
                 on_update=None, on_skip=None, mode="update", plugin=None):
        self.context = context
        self.plugin = plugin
        self.mode = mode if mode in self.MODES else "update"
        self.version = version
        self.notes = notes or tr("Описания изменений нет.")
        self.current = current
        self.kind = kind
        self.size = size
        self.on_update = on_update
        self.on_skip = on_skip
        self.sheet = None
        self.backdrop = None
        self.notes_view = None
        self.fold_arrow = None
        self.fold_head = None
        self.folded = on_update is not None and self.mode == "update"  # picked in the archive: read first
        self.listeners = []
        self._m3e_morphed = []
        self.m3e = False
        self.surface = _theme("key_dialogBackground", -1)
        self.text = _theme("key_dialogTextBlack", -1)
        self.gray = _theme("key_dialogTextGray3", -7829368)
        self.accent = _theme("key_featuredStickers_addButton", -11097861)
        self.on_accent = _theme("key_featuredStickers_buttonText", -1)
        self.plate = _with_alpha(self.text, 14)
        self.pc = _with_alpha(self.accent, 36)
        self.on_pc = self.accent
        self.sc = _with_alpha(self.accent, 26)
        self.on_sc = self.accent
        if plugin is not None:
            from . import m3e
            if m3e.has(plugin, "lists"):
                self.m3e = True
                src = None
                try:
                    player = getattr(plugin, "player", None)
                    if player is not None and getattr(player, "sheet", None) is not None:
                        src = plugin.sheet_fields.get(player.sheet, "colors")
                except Exception:
                    src = None
                if src is None:
                    src = {"background": self.surface, "accent": self.accent, "text": self.text}
                pal = m3e.tonal_palette(src)
                self.surface = int(pal["surface_high"])
                self.text = int(pal["on_surface"])
                self.gray = int(pal["on_surface_var"])
                self.accent = int(pal["primary"])
                self.on_accent = int(pal["on_primary"])
                self.plate = int(pal["surface_mid"])
                self.pc = int(pal["primary_container"])
                self.on_pc = int(pal["on_primary_container"])
                self.sc = int(pal["secondary_container"])
                self.on_sc = int(pal["on_secondary_container"])
        self.bold = jclass("org.telegram.messenger.AndroidUtilities").bold()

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

    def params(self, width, height, top=0, side=0):
        at = jclass("android.widget.LinearLayout$LayoutParams")(width, height)
        at.topMargin = _dp(top)
        at.leftMargin = at.rightMargin = _dp(side)
        return at

    def click(self, view, action):
        listener = OnClickListener(lambda _: action())
        view.setOnClickListener(listener)
        self.listeners.append(view)

    def icon(self):
        return player_icon(self.context, 76)

    def chip(self, text, color, fill):
        view = self.label(13, color, bold=True, center=True)
        view.setText(text)
        view.setPadding(_dp(12 if self.m3e else 10), _dp(5), _dp(12 if self.m3e else 10), _dp(5))
        view.setBackground(_rounded(fill, _dp(16 if self.m3e else 13)))
        return view

    def chips(self):
        row = jclass("android.widget.LinearLayout")(self.context)
        row.setOrientation(0)
        row.setGravity(17)
        pieces = []
        if self.current and self.current != self.version:
            pieces.append(self.chip("%s  →  %s" % (self.current, self.version), self.text, self.plate))
        else:
            pieces.append(self.chip(self.version, self.text, self.plate))
        if self.kind:
            pieces.append(self.chip(self.kind, self.on_pc, self.pc))
        size = _size_text(self.size)
        if size:
            pieces.append(self.chip(size, self.gray, self.plate))
        for index, piece in enumerate(pieces):
            at = self.params(-2, -2)
            at.leftMargin = _dp(6) if index else 0
            row.addView(piece, at)
        return row

    def notes_block(self):
        """"What's new" as a row that opens the notes; the notes in a soft plate under it."""
        column = jclass("android.widget.LinearLayout")(self.context)
        column.setOrientation(1)
        head = jclass("android.widget.LinearLayout")(self.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(14), _dp(12), _dp(10), _dp(12))
        title = self.label(15, self.text, bold=True)
        title.setText(tr("Что нового"))
        head.addView(title, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        self.fold_arrow = self.label(15, self.accent, bold=True)
        head.addView(self.fold_arrow)
        self.notes_view = self.label(14, self.gray if self.m3e else _with_alpha(self.text, 200))
        self.notes_view.setText(self.notes)
        self.notes_view.setLineSpacing(float(_dp(3)), 1.0)
        self.notes_view.setPadding(_dp(14), 0, _dp(14), _dp(14))
        self.notes_view.setTextIsSelectable(False)
        column.addView(head)
        column.addView(self.notes_view)
        card_r = _dp(20 if self.m3e else 14)
        column.setBackground(_rounded(self.plate, card_r))
        self.fold_head = head
        if self.on_update is not None:
            _pressable(head, 0, card_r, _with_alpha(self.text, 30))
            self.click(head, self.toggle)
            from .library_ui import Run
            self.notes_view.post(Run(self.fits))
        else:
            self.fold_arrow.setVisibility(8)
        self.show_fold()
        return column

    def fits(self):
        """Notes that fit folded need no "Open"."""
        layout = self.notes_view.getLayout() if self.notes_view is not None else None
        if layout is None or not self.folded:
            return
        lines = int(layout.getLineCount())
        if lines and lines <= NOTES_FOLDED and int(layout.getEllipsisCount(lines - 1)) == 0:
            self.fold_arrow.setVisibility(8)
            self.fold_head.setOnClickListener(None)
            self.fold_head.setClickable(False)
            self.fold_head.setBackground(None)

    def show_fold(self):
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")
        if self.folded:
            self.notes_view.setMaxLines(NOTES_FOLDED)
            self.notes_view.setEllipsize(TruncateAt.END)
            self.fold_arrow.setText(tr("Открыть"))
        else:
            self.notes_view.setMaxLines(1000)
            self.notes_view.setEllipsize(None)
            self.fold_arrow.setText(tr("Свернуть"))

    def toggle(self):
        self.folded = not self.folded
        self.show_fold()

    def button(self, text, filled, action):
        fg = self.on_accent if filled else (self.on_sc if self.m3e else self.accent)
        bg = self.accent if filled else (self.sc if self.m3e else _with_alpha(self.accent, 26))
        view = self.label(15, fg, bold=True, center=True)
        view.setText(text)
        view.setSingleLine(True)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        view.setPadding(_dp(14 if self.m3e else 12), 0, _dp(14 if self.m3e else 12), 0)
        if self.m3e:
            from .common import sculpt_method
            from java.lang import Boolean as JBoolean, Integer as JInteger
            attach = sculpt_method("sculpt.M3eControls", "attachPressMorph")
            morphed = False
            if attach is not None:
                try:
                    attach.invoke(None, view, JInteger(24), JInteger(12), JInteger(24),
                                  JInteger(int(bg)), JInteger(int(bg)), JBoolean(False))
                    self._m3e_morphed.append(view)
                    morphed = True
                except Exception:
                    morphed = False
            if not morphed:
                _pressable(view, bg, _dp(24), _with_alpha(fg, 50))
        else:
            _pressable(view, bg, _dp(12), _with_alpha(fg, 60))
        self.click(view, action)
        return view

    # -- the sheet

    def build(self):
        LinearLayout = jclass("android.widget.LinearLayout")
        column = LinearLayout(self.context)
        column.setOrientation(1)
        column.setGravity(1)
        column.setPadding(_dp(20), _dp(24), _dp(20), _dp(16))
        column.addView(self.icon(), self.params(_dp(76), _dp(76)))
        name = self.label(20, self.text, bold=True, center=True)
        name.setText(tr("Суккуб плеер"))
        column.addView(name, self.params(-1, -2, top=12))
        subtitle = self.label(14, self.gray, center=True)
        subtitle.setText(self.MODES[self.mode][0] if self.on_update is not None
                         else tr("Обновлён до версии %s") % self.version)
        column.addView(subtitle, self.params(-1, -2, top=2))
        if self.on_update is not None:
            column.addView(self.chips(), self.params(-1, -2, top=14))
        column.addView(self.notes_block(), self.params(-1, -2, top=18))
        if self.on_update is not None:
            column.addView(self.button(self.MODES[self.mode][1], True, self.update), self.params(-1, _dp(48), top=18))
            if self.mode != "update":  # picked in the archive: nothing to put off or skip
                column.addView(self.button(tr("Закрыть"), False, self.close), self.params(-1, _dp(44), top=8))
                scroll = jclass("android.widget.ScrollView")(self.context)
                scroll.addView(column)
                return scroll
            row = LinearLayout(self.context)
            row.setOrientation(0)
            later = self.button(tr("Позже"), False, self.close)
            skip = self.button(tr("Пропустить версию"), False, self.skip)
            at = jclass("android.widget.LinearLayout$LayoutParams")(0, _dp(44), 1.0)
            row.addView(later, at)
            at = jclass("android.widget.LinearLayout$LayoutParams")(0, _dp(44), 1.0)
            at.leftMargin = _dp(8)
            row.addView(skip, at)
            column.addView(row, self.params(-1, -2, top=8))
        else:
            column.addView(self.button(tr("Понятно"), True, self.close), self.params(-1, _dp(48), top=18))
        scroll = jclass("android.widget.ScrollView")(self.context)
        scroll.addView(column)
        return scroll

    def show(self):
        self.sheet = jclass("org.telegram.ui.ActionBar.BottomSheet")(self.context, False)
        content = self.build()
        if self.m3e:
            from java import jarray, jfloat
            bg = jclass("android.graphics.drawable.GradientDrawable")()
            bg.setShape(0)
            bg.setStroke(0, 0)
            bg.setColor(self.surface)
            r = float(_dp(32))
            bg.setCornerRadii(jarray(jfloat)([r, r, r, r, 0.0, 0.0, 0.0, 0.0]))
            content.setBackground(bg)
            try:
                self.sheet.setBackgroundColor(0)
            except Exception:
                pass
        self.sheet.setCustomView(content)
        from .rows import SheetClosed
        self.sheet.setOnDismissListener(SheetClosed(self.close))  # swiped away: the listeners go too
        from .sheets import Backdrop
        self.backdrop = Backdrop(self.context, self.surface)  # before the sheet: not in it
        self.sheet.show()
        self.backdrop.under_sheet(self.sheet)

    def close(self):
        sheet, self.sheet = self.sheet, None
        if self._m3e_morphed:
            from .common import sculpt_method
            rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
            if rel is not None:
                for view in self._m3e_morphed:
                    try:
                        rel.invoke(None, view)
                    except Exception:
                        pass
            self._m3e_morphed = []
        for view in self.listeners:
            view.setOnClickListener(None)  # the listeners hold this sheet: let both go
        self.listeners = []
        self.notes_view = None
        backdrop, self.backdrop = self.backdrop, None
        if backdrop is not None:
            backdrop.release()
        if sheet is not None:
            sheet.dismiss()

    def update(self):
        action = self.on_update
        self.close()
        if action is not None:
            action()

    def skip(self):
        action = self.on_skip
        self.close()
        if action is not None:
            action()
