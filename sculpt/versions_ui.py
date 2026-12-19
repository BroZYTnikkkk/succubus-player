# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Updates -> All versions: every release on GitHub with the plugin's file, newest first. A version opens
its notes and installs it: a newer one, this one again, or an older one as a rollback (updater.offer_version)."""

from .common import VERSION
from .ext_ui import ExtScreen
from .i18n import tr
from . import updater


def date_text(iso):
    """2026-12-07 -> 07.12.2026."""
    parts = str(iso or "").split("-")
    return ".".join(reversed(parts)) if len(parts) == 3 else ""


class VersionsScreen(ExtScreen):
    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Все версии"))
        self.plugin = owner.plugin
        self.versions = None
        self.page()
        self.start_body()
        self.load()

    def load(self):
        self.clear_body()
        self.note(self.body, tr("Загружаю список версий с GitHub…"), top=4)
        self.run(lambda _: updater.fetch_all(self.plugin), self.loaded, self.failed)

    def failed(self, text):
        self.clear_body()
        self.note(self.body, tr("Не удалось загрузить список версий: %s") % text, top=4)
        self.item_row(self.body, tr("Попробовать ещё раз"), None, action=lambda *_: self.load(), icons=("msg_retry",))
        self.m3e_segment_body()

    def loaded(self, versions):
        self.versions = versions
        self.clear_body()
        self.note(self.body, tr("Все выпуски плеера. Нажми на версию: там её «Что нового» и установка. Если новая "
                                "версия не работает у тебя, отсюда можно откатиться на прошлую."), top=4)
        if not versions:
            self.note(self.body, tr("На GitHub пока нет выпусков."))
        else:
            self.section(self.body, tr("Выпуски"))
            for item in versions:
                self.item_row(self.body, item["version"], self.describe(item),
                              action=lambda *_, i=item: self.guarded(self.pick, i), icons=self.icons(item))
        self.item_row(self.body, tr("Все выпуски на GitHub"), updater.PAGE_URL.replace("https://", ""),
                      action=lambda *_: self.guarded(self.owner.open_url, updater.PAGE_URL), icons=("msg_link",))
        self.m3e_segment_body()

    @staticmethod
    def describe(item):
        kind = tr("Dev-сборка") if item["dev"] else (tr("Бета") if item["beta"] else tr("Стабильная"))
        parts = [kind, date_text(item["date"])]
        if item["version"] == VERSION:
            parts.append(tr("установлена"))
        elif updater.newer(VERSION, item["version"]):
            parts.append(tr("старше установленной"))
        else:
            parts.append(tr("новее установленной"))
        return " · ".join(p for p in parts if p)

    @staticmethod
    def icons(item):
        if item["version"] == VERSION:
            return ("msg_check", "msg_select")
        if item["dev"]:
            return ("msg_bots", "msg_settings")
        return ("msg_download",)

    def pick(self, item):
        updater.offer_version(self.plugin, item, self.owner.context, self.owner)
