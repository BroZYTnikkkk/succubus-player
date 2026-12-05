# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Modules: what is installed (on/off, update, remove) and what the catalog on GitHub offers."""

from .i18n import tr
from .ext_ui import ExtScreen


class ModulesScreen(ExtScreen):
    def __init__(self, owner):
        super().__init__(owner, tr("Модули"))
        self.plugin = owner.plugin
        self.host = owner.plugin.modules
        self.catalog = None  # entries of index.json once read
        self.reading = False
        self.failed = None
        self.listener = lambda: self.alive and self.show()
        self.host.listeners.append(self.listener)
        self.page()
        self.note(self.content, tr("Модули — части плеера, которые ставятся отдельно: из каталога на GitHub или файлом .sbm из чата. "
                                   "Модуль работает с правами плеера: ставь только то, чему доверяешь."))
        self.start_body()
        self.show()
        self.refresh()

    def dispose(self):
        if self.listener in self.host.listeners:
            self.host.listeners.remove(self.listener)
        super().dispose()

    def run(self, task, done, failed):
        """task(None) on a thread of its own (the network, the disk); done or failed back on the UI thread.
        Not the extensions' worker: that one would start Mornye's extension manager and word errors for it."""
        import threading
        from android_utils import run_on_ui_thread

        def work():
            try:
                result = task(None)
            except Exception as e:
                self.host.log("screen: %s: %s" % (type(e).__name__, e))
                text = describe_error(e)
                run_on_ui_thread(lambda: self.alive and self.guarded(failed, text))
                return
            run_on_ui_thread(lambda: self.alive and self.guarded(done, result))

        threading.Thread(target=work, name="succubus-modules", daemon=True).start()

    def refresh(self):
        if self.reading:
            return
        self.reading = True
        self.failed = None

        def done(entries):
            self.reading = False
            self.catalog = entries
            self.show()

        def broke(text):
            self.reading = False
            self.failed = text
            self.show()

        self.run(lambda manager: self.host.read_catalog(), done, broke)

    def show(self):
        self.clear_body()
        installed = self.host.installed()
        have = {m["id"]: m for m in installed}
        updates = {e["id"]: e for e in self.host.updates()} if self.catalog is not None else {}
        self.section(self.body, tr("Установленные"))
        if not installed:
            self.note(self.body, tr("Пока ни одного."))
        for manifest in installed:
            module_id = manifest["id"]
            record = self.host.loaded.get(module_id)
            subtitle = manifest.get("description") or ""
            if record is not None and record.error:
                subtitle = tr("Не запустился: %s") % record.error.strip().splitlines()[-1]
            elif module_id in updates:
                subtitle = tr("Есть обновление: %s") % updates[module_id].get("version")
            switch = self.switch(self.host.enabled(module_id), lambda on, m=module_id: self.host.set_enabled(m, on),
                                 manifest.get("name") or module_id)
            title = "%s %s" % (manifest.get("name") or module_id, manifest.get("version") or "")
            self.item_row(self.body, title.strip(), subtitle, lambda m=manifest: self.module_menu(m),
                          icons=("msg_plugins", "msg_bots"), trailing=switch)
        debug = self.switch(self.host.debug_on(), self.debug_changed, tr("Отладочные аддоны"))
        self.item_row(self.body, tr("Отладочные аддоны"),
                      tr("Аддоны, которые помогают авторам модулей искать ошибки (например LFy Diagnostics). Они "
                         "следят за каждым кадром приложения и замедляют его, поэтому выключены. Включаются со "
                         "следующего запуска модулей."), trailing=debug)
        self.section(self.body, tr("Каталог"))
        if self.reading:
            self.note(self.body, tr("Читаю каталог…"))
        elif self.failed:
            self.note(self.body, tr("Каталог не прочитан: %s") % self.failed)
        elif self.catalog is not None:
            fresh = [e for e in self.catalog if e["id"] not in have]
            if not fresh:
                self.note(self.body, tr("Всё из каталога уже стоит."))
            for entry in fresh:
                self.item_row(self.body, "%s %s" % (entry.get("name") or entry["id"], entry.get("version") or ""),
                              entry.get("description") or "", lambda e=entry: self.install(e),
                              icons=("msg_download", "menu_download_round"))
        self.item_row(self.body, tr("Обновить каталог"), None, self.refresh, icons=("msg_retry", "msg_reset"))

    def debug_changed(self, on):
        self.plugin.set_setting("modules_debug", bool(on))
        self.say(tr("Применится после перезапуска плагина или модуля."), "info")

    def install(self, entry):
        self.say(tr("Ставлю «%s»…") % (entry.get("name") or entry["id"]))
        self.run(lambda manager: self.host.install_from_catalog(entry),
                 lambda manifest: self.say(tr("Модуль «%s» установлен.") % manifest.get("name"), "info"),
                 lambda text: self.say(tr("Модуль не установлен: %s") % text))

    def module_menu(self, manifest):
        owner = self.owner
        module_id = manifest["id"]
        menu = owner.make_menu(owner.player.layout, False)
        later = owner.player.start_menu()
        update = {e["id"]: e for e in self.host.updates()}.get(module_id) if self.catalog is not None else None
        if update is not None:
            menu.add(owner.resource("msg_download"), tr("Обновить до %s") % update.get("version"),
                     later(lambda: (menu.dismiss(), self.install(update))))
        record = self.host.loaded.get(module_id)
        if record is not None and record.error:
            menu.add(owner.resource("msg_copy"), tr("Скопировать ошибку"),
                     later(lambda: (menu.dismiss(), self.copy(record.error))))
        menu.add(owner.resource("msg_delete"), tr("Удалить"), later(lambda: (menu.dismiss(), self.remove(manifest))))
        owner.player.show_menu(menu)

    def copy(self, text):
        from android_utils import copy_to_clipboard
        copy_to_clipboard(text)
        self.say(tr("Скопировано."))

    def remove(self, manifest):
        self.host.remove(manifest["id"])
        self.say(tr("Модуль «%s» удалён.") % (manifest.get("name") or manifest["id"]))


def describe_error(error):
    """What went wrong, in the words of this screen."""
    text = str(error)
    low = text.lower()
    if "checksum" in low:
        return tr("файл не совпал с каталогом, попробуй позже")
    if "needs player" in low:
        return tr("нужна более новая версия плеера")
    if "manifest" in low or "module.json" in low or "bad zip" in low or "not a zip" in low:
        return tr("это не модуль плеера (нет верного module.json)")
    if "404" in low:
        return tr("каталог или файл не найден на GitHub (репозиторий открыт?)")
    if "timed out" in low or "resolve" in low or "network" in low or "connection" in low or "urlopen" in low:
        return tr("нет связи с GitHub")
    return text
