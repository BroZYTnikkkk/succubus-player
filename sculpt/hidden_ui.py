# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Library -> Hidden songs (P-19): songs hidden from the library lists, with "Restore" per song and
"Restore all"."""

from .ext_ui import ExtScreen
from .i18n import tr
from .music import songs_label


class HiddenSongsScreen(ExtScreen):
    """Plain skeleton list of hidden songs built from ExtScreen helpers and sheets.confirm."""

    LINK = "hidden"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Скрытые песни"))
        self.plugin = owner.plugin
        self.page()
        self.start_body()
        if not self.plugin.music.loaded:
            self.plugin.music.scan()
        self.show()

    def refresh(self):
        self.show()

    def show(self):
        self.clear_body()
        entries = self.plugin.music.hidden_entries()
        if not entries:
            # DESIGN: empty state look and spacing for the hidden songs screen
            self.note(self.body, tr("Скрытых песен пока нет. Скрыть песню можно через её меню в медиатеке или "
                                    "очереди — файл на телефоне останется."), top=8)
            return
        self.note(self.body, tr("Эти песни не показываются в медиатеке, поиске, миксах и на «Главной». В очередях "
                                "и плейлистах, куда они уже попали, они продолжают играть; файлы не удаляются."),
                  top=4)
        # DESIGN: placement and style of the "Вернуть все" control (header button vs top row)
        self.item_row(self.body, tr("Вернуть все"), tr("Показать снова в медиатеке: %s") % songs_label(len(entries)),
                      action=self.confirm_restore_all, icons=("msg_reset", "msg_retry"))
        self.section(self.body, tr("Скрытые песни (%d)") % len(entries))
        side = max(40, self.look.row_cover - 8)
        # DESIGN: row layout, cover/missing-file look, and ListView/search if the hidden list grows large
        for entry in entries:
            path = entry["path"]
            if entry["present"]:
                image = self.owner.cover_view(self.look.row_radius, side)
                self.owner.bind_cover(image, path, side)
                icons = None
            else:
                image = None
                icons = ("msg_music", "msg_played")
            subtitle = entry["artist"]
            if not entry["present"]:
                subtitle = "%s · %s" % (subtitle, tr("файл не найден")) if subtitle else tr("файл не найден")
            button = self.pill(tr("Вернуть"), False, lambda p=path: self.restore_one(p))
            self.item_row(self.body, entry["title"], subtitle, image=image, icons=icons, trailing=button)
        self.m3e_segment_body()

    def restore_one(self, path):
        if self.plugin.music.unhide([path]):
            self.say(tr("Песня возвращена в медиатеку."), "saved_messages")

    def confirm_restore_all(self):
        count = self.plugin.music.hidden_count()
        if not count:
            return
        from .sheets import confirm
        confirm(self.owner.context, tr("Вернуть все скрытые песни?"),
                tr("%s снова появятся в медиатеке, поиске и миксах.") % songs_label(count),
                tr("Вернуть все"), self.restore_all, owner=self.owner, icons=("msg_reset", "msg_retry"))

    def restore_all(self):
        count = self.plugin.music.unhide_all()
        if count:
            self.say(tr("Возвращено в медиатеку: %s.") % songs_label(count), "saved_messages")
