# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Settings -> Design -> Own themes (P-39): the designs, the person's themes grown from them, and a theme's text
(sculpt/themes.py). A design stays as it is; what is changed is always a copy."""

from android_utils import run_on_ui_thread
from java import jclass

from . import styles, themes
from .common import _dp
from .ext_ui import ExtScreen
from .i18n import tr
from .settings_ui import _segment_m3e_body

CHECK = ("msg_text_check",)


def design_name(design):
    return next((tr(label) for value, label in styles.DESIGN_CHOICES if value == design), "Sculpt")


def theme_name():
    """What the row in "Design" says: the theme in use, or that none is."""
    theme = styles.active_theme
    return tr("Сейчас дизайн как есть") if theme is None else theme.name


def notes_text(notes):
    """What was not understood in a theme's text, line by line."""
    lines = [tr("Строка %d: %s") % (line, words) for line, words in notes[:6]]
    if len(notes) > 6:
        lines.append(tr("И ещё замечаний: %d") % (len(notes) - 6))
    return "\n".join(lines)


def code_field(screen, text):
    """The field a theme's text is typed in."""
    field = jclass("android.widget.EditText")(screen.owner.context)
    field.setText(text)
    field.setTextSize(2, 14.0)
    field.setTypeface(jclass("android.graphics.Typeface").MONOSPACE)
    field.setInputType(0x1 | 0x20000 | 0x80000)  # text, many lines, no suggestions
    field.setSingleLine(False)
    field.setBackground(None)
    field.setPadding(_dp(16), _dp(6), _dp(16), _dp(24))
    field.setContentDescription(tr("Код темы"))
    screen.tint_text(field, "text")
    return field


class ThemesScreen(ExtScreen):
    LINK = "themes"

    def __init__(self, owner):
        super().__init__(owner, tr("Свои темы"))
        self.plugin = owner.plugin
        self.store = themes.store(self.plugin)
        self.page()
        self.start_body()
        self.show()

    def show(self):
        from .looks import current as look_now
        self.look = look_now()
        self.clear_body()
        design, active = styles.design_of(self.plugin), styles.active_theme
        self.note(self.body, tr("Тема — это копия дизайна, которую можно менять. Сам дизайн остаётся прежним."), top=4)
        self.item_row(self.body, tr("Изменить вид"), active.name if active is not None else tr("Сделает копию: %s") % design_name(design),
                      self.edit, icons=("msg_customize", "msg_edit"), trailing=self._chevron(), link="edit")
        self.item_row(self.body, tr("Сделать копию"), active.name if active is not None else design_name(design), self.ask_copy,
                      icons=("msg_copy",), link="copy")
        self.item_row(self.body, tr("Вставить тему из буфера"), None, self.paste, icons=("su_paste", "msg_download"), link="paste")
        self.section(self.body, tr("Мои темы"))
        mine = [theme for theme in (self.store.load(name) for name in self.store.ids()) if theme is not None]
        for theme in mine:
            on = active is not None and active.id == theme.id
            anchor = []
            more = self.icon_button(("ic_ab_other",), tr("Действия с темой «%s»") % theme.name, self.menu, anchor, theme)
            anchor.append(more)
            more.setLayoutParams(self.owner.params(40, 40))
            self.item_row(self.body, theme.name, tr("на основе: %s") % design_name(theme.base), lambda t=theme: self.use(t.id),
                          icons=CHECK if on else ("msg_palette", "msg_theme"), trailing=more)
        if not mine:
            self.note(self.body, tr("Пока пусто. Сделай копию дизайна, и её можно будет менять."))
        self.section(self.body, tr("Готовые дизайны"))
        for value, label in styles.DESIGN_CHOICES:
            on = active is None and value == design
            self.item_row(self.body, tr(label), None, lambda v=value: self.use_design(v),
                          icons=CHECK if on else ("msg_customize", "msg_theme"))
        _segment_m3e_body(self)

    def soon(self):
        run_on_ui_thread(lambda: self.alive and self.guarded(self.show))

    def use(self, name):
        if themes.use(self.plugin, name) is None:
            self.say(tr("Тему не удалось прочитать."))
        self.soon()

    def use_design(self, design):
        themes.leave(self.plugin)
        self.plugin.set_setting("player_design", design)
        self.plugin.settings_changed()
        self.soon()

    def edit(self, theme=None):
        """The live editor (themes_edit.py), of the theme in use, or of the one whose menu it is."""
        from .themes_edit import open_editor
        active = styles.active_theme
        if theme is not None and (active is None or active.id != theme.id):
            themes.use(self.plugin, theme.id)
        open_editor(self.owner.player, self.say, back=True)

    def ask_copy(self):
        from .sheets import ask_text
        source = styles.active_theme.name if styles.active_theme is not None else design_name(styles.design_of(self.plugin))
        ask_text(self.owner.context, tr("Название темы"), tr("Моя: %s") % source, tr("Создать"), lambda name: self.guarded(self.copy, name),
                 owner=self.owner, empty=tr("Напиши название."), max_length=themes.NAME)

    def copy(self, name):
        self.use(themes.copy_current(self.plugin, name))

    def paste(self):
        clip = None
        try:
            data = self.owner.context.getSystemService("clipboard").getPrimaryClip()
            if data is not None and data.getItemCount() > 0:
                clip = str(data.getItemAt(0).coerceToText(self.owner.context))
        except Exception:
            clip = None
        if not clip or "@theme" not in clip:
            self.say(tr("В буфере нет темы: скопируй её текст целиком, он начинается с @theme."))
            return
        theme = themes.read(clip)
        self.use(self.store.save(theme))
        self.say(tr("Тема «%s» добавлена.") % theme.name if not theme.notes else
                 tr("Тема «%s» добавлена, но понятно не всё. Замечаний: %d, они в её коде.") % (theme.name, len(theme.notes)))

    def menu(self, anchor, theme):
        owner = self.owner
        menu = owner.make_menu(anchor[0], False)
        later = owner.player.start_menu()
        for icon, text, action in (("msg_customize", tr("Изменить вид"), lambda: self.edit(theme)), ("msg_log", tr("Код темы"), lambda: owner.push(ThemeCodeScreen(owner, theme.id, self))),
                                   ("msg_edit", tr("Переименовать"), lambda: self.ask_name(theme)),
                                   ("msg_copy", tr("Скопировать текст темы"), lambda: self.copy_text(theme)),
                                   ("msg_delete", tr("Удалить тему"), lambda: self.ask_delete(theme))):
            menu.add(owner.resource(icon), text, later(lambda run=action: (menu.dismiss(), self.guarded(run))))
        owner.player.show_menu(menu)

    def copy_text(self, theme):
        jclass("org.telegram.messenger.AndroidUtilities").addToClipboard(theme.text)
        self.say(tr("Текст темы скопирован. Отправь его или вставь в другом клиенте."))

    def ask_name(self, theme):
        from .sheets import ask_text
        ask_text(self.owner.context, tr("Название темы"), theme.name, tr("Сохранить"), lambda name: self.guarded(self.rename, theme, name),
                 owner=self.owner, empty=tr("Напиши название."), max_length=themes.NAME)

    def rename(self, theme, name):
        theme.text = themes.rename(theme.text, name, theme.base)
        self.store.save(theme)
        active = styles.active_theme
        if active is not None and active.id == theme.id:
            active.name, active.text = themes.clean_name(name), theme.text
        self.soon()

    def ask_delete(self, theme):
        from .sheets import confirm
        confirm(self.owner.context, tr("Удалить тему «%s»?") % theme.name, tr("Вернуть её будет нельзя. Дизайн останется."),
                tr("Удалить"), lambda: self.guarded(self.delete, theme), owner=self.owner, icons=("msg_delete",), danger=True)

    def delete(self, theme):
        active = styles.active_theme
        if active is not None and active.id == theme.id:
            themes.use(self.plugin, "")
        self.store.delete(theme.id)
        self.soon()


class ThemeCodeScreen(ExtScreen):
    """A theme's text: changed by hand, checked line by line, drawn at once on "Apply"."""

    LINK = None

    def __init__(self, owner, name, came_from):
        self.store = themes.store(owner.plugin)
        self.theme = self.store.load(name)
        super().__init__(owner, tr("Код темы"), self.theme.name)
        self.plugin = owner.plugin
        self.came_from = came_from
        self.page()
        self.start_body()
        self.show()

    def show(self):
        self.clear_body()
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.note(self.body, tr("Меняй числа после двоеточия. Непонятную строку плеер пропустит и скажет, где она."), top=4)
        self.answer = self.label(13, "accent")
        self.answer.setPadding(_dp(16), _dp(8), _dp(16), 0)
        self.answer.setVisibility(8)
        self.body.addView(self.answer, Params(-1, -2))
        buttons = jclass("android.widget.LinearLayout")(self.owner.context)
        buttons.setPadding(_dp(16), _dp(10), _dp(16), _dp(6))
        for text, main, action in ((tr("Применить"), True, self.apply), (tr("Все слова"), False, self.words)):
            place = Params(-2, -2)
            place.setMarginEnd(_dp(8))
            buttons.addView(self.pill(text, main, action), place)
        self.body.addView(buttons, Params(-1, -2))
        self.field = code_field(self, self.theme.text)
        self.body.addView(self.field, Params(-1, -2))
        self.tell(self.theme.notes)

    def tell(self, notes, done=""):
        text = notes_text(notes) or done
        self.answer.setText(text)
        self.answer.setVisibility(0 if text else 8)

    def apply(self):
        theme = themes.read(str(self.field.getText()))
        theme.id = self.theme.id
        self.store.save(theme)
        self.theme = theme
        themes.use(self.plugin, theme.id)
        self.tell(theme.notes, tr("Готово, тема на экране плеера."))
        self.came_from.soon()

    def words(self):
        """All that this design's theme may say, at its own values: what is missing goes to the end of the text."""
        whole = themes.of_design(self.theme.base, self.theme.name)
        now = themes.read(str(self.field.getText()))
        text = now.text
        added = [key for key in whole.values if key not in now.values]
        for selector, name in added:
            kind = themes.FIELDS[selector][name].kind
            text = themes.change(text, selector, name, kind.write(whole.values[selector, name]))
        self.field.setText(text)
        self.tell(now.notes, tr("Добавлено строк: %d") % len(added))
