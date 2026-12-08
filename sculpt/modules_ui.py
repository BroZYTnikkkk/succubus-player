# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Modules: what is installed (on/off, update, remove) and what the catalog on GitHub offers."""

from android_utils import run_on_ui_thread

from .i18n import tr
from .ext_ui import ExtScreen


class ModulesScreen(ExtScreen):
    def __init__(self, owner):
        super().__init__(owner, tr("Модули"))
        self.plugin = owner.plugin
        self.host = owner.plugin.modules
        self.catalog = None  # entries of index.json once read
        self.wanted = None  # a module a link pointed at that is not installed: its catalog row is lit when it shows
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
            row, _, _ = self.item_row(self.body, title.strip(), subtitle, lambda m=module_id: self.open_module(m),
                                      icons=("msg_plugins", "msg_bots"), trailing=switch)
            self.link_on_hold(row, "module." + module_id)  # a link to it, for someone else to install it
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
                row, _, _ = self.item_row(self.body, "%s %s" % (entry.get("name") or entry["id"], entry.get("version") or ""),
                                          entry.get("description") or "", lambda e=entry: self.install(e),
                                          icons=("msg_download", "menu_download_round"))
                self.link_on_hold(row, "module." + entry["id"])
                if entry["id"] == self.wanted:
                    self.wanted = None
                    run_on_ui_thread(lambda r=row: self.flash(r), 300)
        self.item_row(self.body, tr("Обновить каталог"), None, self.refresh, icons=("msg_retry", "msg_reset"))

    def debug_changed(self, on):
        self.plugin.set_setting("modules_debug", bool(on))
        self.say(tr("Применится после перезапуска плагина или модуля."), "info")

    def install(self, entry):
        self.say(tr("Ставлю «%s»…") % (entry.get("name") or entry["id"]))
        self.run(lambda manager: self.host.install_from_catalog(entry),
                 lambda manifest: self.say(tr("Модуль «%s» установлен.") % manifest.get("name"), "info"),
                 lambda text: self.say(tr("Модуль не установлен: %s") % text))

    def open_module(self, module_id):
        self.owner.push(ModuleScreen(self.owner, module_id, self))

    def point_at(self, module_id):
        """A module's link: its own screen when it is installed, else its row in the catalog, lit once read."""
        if any(m["id"] == module_id for m in self.host.installed()):
            self.open_module(module_id)
            return
        self.wanted = module_id
        self.say(tr("Модуль «%s» не установлен: он в каталоге ниже, нажатие ставит его.") % module_id)
        if self.catalog is not None:
            self.show()

    def update_for(self, module_id):
        """The catalog's newer version of the module, once the catalog is read; else None."""
        if self.catalog is None:
            return None
        return {e["id"]: e for e in self.host.updates()}.get(module_id)


class ModuleScreen(ExtScreen):
    """One module: on or off, what it is, its own settings (Api.settings), its update and its removal."""

    def __init__(self, owner, module_id, modules):
        self.plugin = owner.plugin
        self.host = owner.plugin.modules
        self.module_id = module_id
        self.modules = modules  # the list it was opened from (its catalog knows the updates), or None
        manifest = self.host.manifest(module_id) or {}
        super().__init__(owner, manifest.get("name") or module_id, manifest.get("version") or "")
        self.listener = lambda: self.alive and self.show()
        self.host.listeners.append(self.listener)
        self.page()
        self.start_body()
        self.show()

    def dispose(self):
        if self.listener in self.host.listeners:
            self.host.listeners.remove(self.listener)
        super().dispose()

    def show(self):
        self.clear_body()
        module_id = self.module_id
        manifest = self.host.manifest(module_id)
        if manifest is None:
            self.note(self.body, tr("Модуль удалён."))
            return
        name = manifest.get("name") or module_id
        record = self.host.loaded.get(module_id)
        enabled = self.host.enabled(module_id)
        if record is not None and record.error:
            state = tr("Не запустился: %s") % record.error.strip().splitlines()[-1]
        else:
            state = tr("Работает") if enabled and record is not None else tr("Выключен")
        switch = self.switch(enabled, lambda on: self.host.set_enabled(module_id, on), name)
        self.item_row(self.body, tr("Модуль включён"), state, trailing=switch)
        about = manifest.get("description") or ""
        authors = manifest.get("authors") or []
        if authors:
            about = (about + "\n\n" if about else "") + tr("Авторы: %s") % ", ".join(authors)
        if about:
            self.note(self.body, about)
        build = self.host.settings_page(module_id) if enabled else None
        if build is not None:
            from .settings_ui import ModulePage
            try:
                build(ModulePage(self))
            except Exception as e:
                self.plugin.report("settings of module %s" % module_id, e)
        elif not enabled:
            self.note(self.body, tr("Настройки модуля появятся, когда он включён."))
        elif record is not None and not record.error:
            self.note(self.body, tr("У этого модуля нет своих настроек."))
        self.section(self.body, tr("Модуль"))
        update = self.modules.update_for(module_id) if self.modules is not None else None
        if update is not None:
            self.item_row(self.body, tr("Обновить до %s") % update.get("version"), None,
                          lambda: self.modules.install(update), icons=("msg_download", "menu_download_round"))
        if record is not None and record.error:
            self.item_row(self.body, tr("Скопировать ошибку"), None, lambda: self.copy(record.error),
                          icons=("msg_copy",))
        self.item_row(self.body, tr("Удалить"), None, lambda: self.remove(name), icons=("msg_delete",))

    def copy(self, text):
        from android_utils import copy_to_clipboard
        copy_to_clipboard(text)
        self.say(tr("Скопировано."))

    def remove(self, name):
        self.host.remove(self.module_id)
        self.say(tr("Модуль «%s» удалён.") % name)
        back = getattr(self.owner, "back", None)
        if back is not None:
            back()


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


class ModulesTab(ExtScreen):
    """The Modules tab's first screen (P-38): each installed module with the menu it brings (Api.provide
    "tab_menu:<id>", built like its settings page), else a row to its page; under them, the modules themselves and
    the catalog."""

    def __init__(self, owner):
        super().__init__(owner, tr("Модули"))
        self.plugin = owner.plugin
        self.host = owner.plugin.modules
        self.listener = lambda: self.alive and run_on_ui_thread(lambda: self.alive and self.guarded(self.show))
        if self.host is not None:
            self.host.listeners.append(self.listener)
        self.page(large=True)
        self.start_body()
        self.show()

    def dispose(self):
        if self.host is not None and self.listener in self.host.listeners:
            self.host.listeners.remove(self.listener)
        super().dispose()

    def refresh(self):
        self.show()

    def show(self):
        from .settings_ui import ModulePage
        self.clear_body()
        host = self.host
        installed = host.installed() if host is not None else []
        shown = 0
        plain = []  # modules without a menu of their own: rows under the menus
        for manifest in installed:
            module_id = manifest["id"]
            name = manifest.get("name") or module_id
            record = host.loaded.get(module_id)
            if not host.enabled(module_id) or record is None or record.error:
                continue
            shown += 1
            build = host.get("tab_menu:" + module_id)
            if build is None:
                plain.append((module_id, name))
                continue
            self.section(self.body, name)
            try:
                build(ModulePage(self))
            except Exception as e:
                self.plugin.report("tab menu of module %s" % module_id, e)
        if not shown:
            self.note(self.body, tr("Модули добавляют плееру новое: поиск и скачивание из сервисов Mornye, тексты "
                                    "LyricFy, связь с компьютером. Их меню появятся здесь."), size=15, top=4)
        self.section(self.body, tr("Модули"))
        for module_id, name in plain:
            self.item_row(self.body, name, tr("Настройки модуля"), lambda m=module_id: self.open_module(m),
                          icons=("msg_plugins", "msg_bots"))
        count = len(installed)
        self.item_row(self.body, tr("Установленные и каталог"),
                      tr("Установлено: %d") % count if count else tr("Пока ни одного"),
                      self.open_list, icons=("msg_plugins", "msg_bots"))

    def open_module(self, module_id):
        self.owner.push(ModuleScreen(self.owner, module_id, None))

    def open_list(self):
        self.owner.push(ModulesScreen(self.owner))
