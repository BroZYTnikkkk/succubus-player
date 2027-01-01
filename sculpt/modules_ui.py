# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Modules: what is installed (on/off, update, remove) and what the catalog on GitHub offers."""

from java import jclass
from android_utils import run_on_ui_thread

from .common import _dp
from .i18n import tr
from .ext_ui import ExtScreen
from .spread import run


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
                ver_label = str(updates[module_id].get("version") or "")
                if updates[module_id].get("dev"):
                    ver_label += " (Dev)"
                elif updates[module_id].get("beta"):
                    ver_label += " (%s)" % tr("Бета")
                subtitle = tr("Есть обновление: %s") % ver_label
            switch = self.switch(self.host.enabled(module_id), lambda on, m=module_id: self.host.set_enabled(m, on),
                                 manifest.get("name") or module_id)
            title = "%s %s" % (manifest.get("name") or module_id, manifest.get("version") or "")
            row, _, _ = self.item_row(self.body, title.strip(), subtitle, lambda m=module_id: self.open_module(m),
                                      icons=("msg_plugins", "msg_bots"), trailing=switch)
            self.long_click(row, lambda view, m=module_id: self.share_menu(view, m))  # the module itself, not a link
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
                if entry["id"] == self.wanted:
                    self.wanted = None
                    run_on_ui_thread(lambda r=row: self.flash(r), 300)
        self.item_row(self.body, tr("Обновить каталог"), None, self.refresh, icons=("msg_retry", "msg_reset"))
        self.m3e_segment_body()

    # -- a module sent on: its .sbm, the way a chat installs it (BroNik: a link is no use here)

    def share_menu(self, anchor, module_id):
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        menu.add(owner.resource("msg_share") or 0, tr("Поделиться модулем"),
                 later(lambda: (menu.dismiss(), self.share(module_id))))
        owner.player.show_menu(menu)
        return True

    def share(self, module_id):
        context = self.owner.context
        cache = str(context.getCacheDir().getAbsolutePath())
        self.run(lambda _: pack_module(self.host, module_id, cache), lambda path: send_file(context, path),
                 lambda text: self.say(tr("Модуль не собран: %s") % text))

    def install(self, entry):
        """An update goes on at once; a module that is not here yet is asked about first."""
        name = entry.get("name") or entry["id"]
        if any(m["id"] == entry["id"] for m in self.host.installed()):
            self.put(entry)
            return
        if not entry.get("signed_by") and not entry.get("dev"):
            self.say(tr("Модуль не установлен: %s") % describe_error("signature"))
            return
        from .sheets import confirm
        if entry.get("dev"):
            size = int(entry.get("dev_size") or 0)
            note = tr("Dev-сборка с GitHub Actions, без подписи автора. Модуль получит те же права, что и плеер.")
        else:
            size = sum(int(item.get("size") or 0) for item in entry.get("files") or ())
            note = tr("Скачается с GitHub плеера, подпись автора (%s) проверена. Модуль получит "
                      "те же права, что и плеер.") % entry["signed_by"]
        confirm(self.owner.context, tr("Установить модуль?"),
                "%s %s · %s\n%s\n\n%s" % (name, entry.get("version") or "", tr("%d КБ") % max(1, size // 1024),
                                         ", ".join(entry.get("authors") or []), note),
                tr("Установить"), lambda: self.alive and self.put(entry), owner=self.owner,
                icons=("msg_download", "menu_download_round"))

    def put(self, entry):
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
        update = self.update_entry()
        if update is not None:  # first, not at the bottom (BroNik 2026-12-11)
            ver_label = str(update.get("version") or "")
            if update.get("dev"):
                ver_label += " (Dev)"
            elif update.get("beta"):
                ver_label += " (%s)" % tr("Бета")
            self.item_row(self.body, tr("Обновить до %s") % ver_label,
                          tr("Сейчас %s") % manifest.get("version"), lambda: self.install(update),
                          icons=("msg_download", "menu_download_round"))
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
        if record is not None and record.error:
            self.item_row(self.body, tr("Скопировать ошибку"), None, lambda: self.copy(record.error),
                          icons=("msg_copy",))
        self.item_row(self.body, tr("Удалить"), None, lambda: self.remove(name), icons=("msg_delete",))
        self.m3e_segment_body()

    def update_entry(self):
        """The catalog's newer version of this module, when the catalog was read this run; else None."""
        if self.host.catalog is None:
            return None
        return {e["id"]: e for e in self.host.updates()}.get(self.module_id)

    def install(self, entry):
        if self.modules is not None:
            self.modules.install(entry)
            return
        import threading
        name = entry.get("name") or entry["id"]
        self.say(tr("Ставлю «%s»…") % name)

        def work():
            try:
                self.host.install_from_catalog(entry)
                text = tr("Модуль «%s» обновлён до %s.") % (name, entry.get("version"))
            except Exception as e:
                text = tr("Модуль «%s» не обновлён: %s") % (name, describe_error(e))
            run_on_ui_thread(lambda: self.alive and self.say(text))

        threading.Thread(target=work, name="succubus-module-update", daemon=True).start()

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
    if "signature" in low:
        return tr("нет подписи авторов плеера, такой файл плеер не ставит")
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

    shows = 0  # show() calls so far

    def __init__(self, owner, large=True, slowly=False):
        """large: a tab's first screen; without the Player button it opens from Settings, with a way back."""
        super().__init__(owner, tr("Модули"))
        self.plugin = owner.plugin
        self.host = owner.plugin.modules
        self.listener = lambda: self.alive and run_on_ui_thread(lambda: self.alive and self.guarded(self.show))
        if self.host is not None:
            self.host.listeners.append(self.listener)
        self.installing = set()  # module ids being updated now
        self._m3e_groups = []
        self.large = large
        self.asked = False
        self.raise_up(slowly)

    def building(self):
        self.page(large=self.large)
        self.start_body()
        yield
        yield from self.showing()
        if self.owner.visible:
            self.opened()

    def opened(self):
        """The tab is on the screen: made ahead of that (ahead.py), it asks nothing of the network."""
        if self.host is not None and self.host.catalog is None and not self.asked:
            self.asked = True
            self.read_catalog()

    def _m3e_release_cards(self):
        groups = getattr(self, "_m3e_groups", None)
        if not groups:
            return
        from .common import sculpt_method
        rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
        for group in groups:
            if rel is None or group is None:
                continue
            try:
                for i in range(int(group.getChildCount())):
                    ch = group.getChildAt(i)
                    if ch is not None:
                        rel.invoke(None, ch)
            except Exception:
                pass
        self._m3e_groups = []

    def _m3e_paint_cards(self):
        if getattr(self.look, "key", None) != "m3e":
            return
        from . import m3e
        from .kit import apply_segmented_group
        pal = m3e.tonal_palette(self.owner.colors)
        groups = getattr(self, "_m3e_groups", None)
        if groups:
            flat = m3e.get(self.plugin, "m3e_list_style") == m3e.LIST_FLAT
            for group in groups:
                apply_segmented_group(group, self.look, self.owner.colors, compact=True, flat=flat)
        plates = getattr(self, "_m3e_icon_plates", None)
        if plates:
            bg_c = int(pal["secondary_container"])
            fg_c = int(pal["on_secondary_container"])
            for plate_bg, icon_v in plates:
                try:
                    plate_bg.setColor(bg_c)
                    self.owner.tint(icon_v, fg_c)
                    icon_v.invalidate()
                except Exception:
                    pass

    def clear_body(self):
        self._m3e_release_cards()
        self._m3e_icon_plates = []
        super().clear_body()

    def colors_changed(self):
        self._m3e_paint_cards()

    def refresh_m3e(self):
        super().refresh_m3e()
        self._m3e_paint_cards()

    def read_catalog(self):
        """The catalog once per run of the player, for the updates over the cards (the host keeps it)."""
        import threading

        def work():
            try:
                self.host.read_catalog()
            except Exception as e:
                self.host.log("modules tab: catalog: %s" % e)
                return
            run_on_ui_thread(lambda: self.alive and self.guarded(self.show))

        threading.Thread(target=work, name="succubus-modules-tab", daemon=True).start()

    def update(self, entries):
        """Puts the catalog's newer versions in, one after another, on a thread of its own."""
        import threading
        entries = [e for e in entries if e["id"] not in self.installing]
        if not entries:
            return
        self.installing.update(e["id"] for e in entries)
        self.show()

        def work():
            for entry in entries:
                name = entry.get("name") or entry["id"]
                try:
                    self.host.install_from_catalog(entry)
                    text, kind = tr("Модуль «%s» обновлён до %s.") % (name, entry.get("version")), "info"
                except Exception as e:
                    self.host.log("modules tab: update %s: %s" % (entry["id"], e))
                    text, kind = tr("Модуль «%s» не обновлён: %s") % (name, describe_error(e)), None
                finally:
                    self.installing.discard(entry["id"])
                run_on_ui_thread(lambda t=text, k=kind: self.alive and (self.say(t, k) if k else self.say(t)))
            run_on_ui_thread(lambda: self.alive and self.guarded(self.show))

        threading.Thread(target=work, name="succubus-modules-update", daemon=True).start()

    def updates_plate(self):
        """Newer versions on top of the tab (BroNik 2026-12-11: the update was at the very bottom)."""
        host = self.host
        if host is None or host.catalog is None:
            return
        entries = host.updates()
        if not entries:
            return
        have = {m["id"]: m for m in host.installed()}
        plate = self.plate(tr("Обновления"))
        for entry in entries:
            manifest = have.get(entry["id"]) or {}
            name = entry.get("name") or manifest.get("name") or entry["id"]
            if entry["id"] in self.installing:
                second = tr("Обновляю…")
            else:
                second = tr("Сейчас %s, нажми, чтобы обновить") % manifest.get("version")
            self.item_row(plate, tr("«%s» %s") % (name, entry.get("version")), second,
                          lambda e=entry: self.update([e]), icons=("msg_download", "menu_download_round"))
        if len(entries) > 1:
            self.item_row(plate, tr("Обновить все"), None, lambda: self.update(entries), icons=("msg_retry", "msg_reset"))

    def dispose(self):
        self._m3e_release_cards()
        if self.host is not None and self.listener in self.host.listeners:
            self.host.listeners.remove(self.listener)
        super().dispose()

    def refresh(self):
        self.show()

    def refreshing(self):
        return self.showing()

    # each module's mark on its card; a module may name its own in module.json ("icons": [...])
    ICONS = {"lyricfy": ("formatting_quote", "menu_select_quote", "msg_message"),
             "mornye_search": ("menu_download_round", "msg_download"),
             "mornye_link": ("msg2_devices", "menu_devices", "msg_link")}

    def show(self):
        self.shows += 1
        run(self.showing())

    def showing(self):
        """show() in parts; the cards shown at once meanwhile (show()) are the newer ones."""
        from .settings_ui import ModulePage
        shows = self.shows
        self.clear_body()
        host = self.host
        installed = host.installed() if host is not None else []
        off = []  # switched off or broken: one card of rows at the end
        shown = 0
        self.updates_plate()
        for manifest in installed:
            yield
            if shows != self.shows:
                return
            module_id = manifest["id"]
            record = host.loaded.get(module_id)
            if not host.enabled(module_id):
                off.append((manifest, tr("Выключен")))
                continue
            if record is None or record.error:
                off.append((manifest, tr("Не загрузился, подробности в его настройках")))
                continue
            shown += 1
            build = host.get("tab_menu:" + module_id)
            plate = self.module_card(manifest, build is not None)
            if build is None:
                continue
            yield
            if shows != self.shows:
                return
            body = self.body
            self.body = plate  # the module's rows go on its card (ModulePage adds to screen.body)
            try:
                build(ModulePage(self))
            except Exception as e:
                self.plugin.report("tab menu of module %s" % module_id, e)
            finally:
                self.body = body
        yield
        if shows != self.shows:
            return
        if not shown:
            self.note(self.body, tr("Модули добавляют плееру новое: поиск и скачивание из сервисов Mornye, тексты "
                                    "LyricFy, связь с компьютером. Их меню появятся здесь."), size=15, top=4)
        if off:
            plate = self.plate(tr("Выключенные"))
            for manifest, why in off:
                self.item_row(plate, manifest.get("name") or manifest["id"], why,
                              lambda m=manifest["id"]: self.open_module(m), icons=self.icons(manifest))
        plate = self.plate(tr("Каталог"))
        count = len(installed)
        line = tr("Установлено: %d") % count if count else tr("Пока ни одного")
        updates = len(host.updates()) if host is not None and getattr(host, "catalog", None) else 0
        if updates:
            line += " · " + tr("обновлений: %d") % updates
        self.item_row(plate, tr("Установленные и каталог"), line, self.open_list, icons=("msg_plugins", "msg_bots"),
                      trailing=self.chevron())
        self._m3e_paint_cards()

    def icons(self, manifest):
        own = manifest.get("icons")
        if isinstance(own, list) and own:
            return tuple(str(name) for name in own)
        return self.ICONS.get(manifest["id"], ("msg_plugins", "msg_bots"))

    @staticmethod
    def summary(manifest):
        """The description's first phrase: what the module is, in a line or two."""
        text = str(manifest.get("summary") or manifest.get("description") or "").strip()
        for mark in (". ", ": "):
            if mark in text:
                text = text.split(mark, 1)[0]
        if len(text) > 80 and "," in text[:80]:
            text = text[:text[:80].rindex(",")]
        return text.rstrip(".")

    def plate(self, title=None):
        """A rounded plate for rows (edge to edge in the designs that divide rows by hairlines), a small name over it."""
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        if title:
            self.section(self.body, title)
        plate = jclass("android.widget.LinearLayout")(self.owner.context)
        plate.setOrientation(1)
        place = Params(-1, -2)
        if getattr(self.look, "key", None) == "m3e":
            # Segmented card container: each direct child gets 20/4dp corners, 2dp gap, and surface_mid via apply_segmented_group.
            place.setMargins(_dp(16), _dp(2 if title else 12), _dp(16), _dp(4))
            self._m3e_groups.append(plate)
        elif self.look.divider:
            place.setMargins(0, _dp(0 if title else 12), 0, 0)
        else:
            self.back(plate, "card", _dp(self.look.card_radius))
            plate.setPadding(0, _dp(4), 0, _dp(4))
            place.setMargins(_dp(12), _dp(4 if title else 12), _dp(12), 0)
        self.body.addView(plate, place)
        return plate

    def module_card(self, manifest, has_menu):
        """The module's card: its mark, name, version and what it is; the gear (or the whole head, when it has no
        menu) opens its page. Returns the plate its menu rows go on."""
        owner = self.owner
        module_id = manifest["id"]
        is_m3e = getattr(self.look, "key", None) == "m3e"
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        plate = self.plate()
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(16), _dp(12), _dp(12 if is_m3e else 8), _dp(12) if has_menu else _dp(14))
        mark = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(mark, self.icons(manifest))
        if is_m3e:
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            plate_bg = jclass("android.graphics.drawable.GradientDrawable")()
            plate_bg.setShape(0)
            plate_bg.setStroke(0, 0)
            plate_bg.setCornerRadius(float(_dp(20)))
            plate_bg.setColor(int(pal["secondary_container"]))
            mark.setBackground(plate_bg)
            owner.tint(mark, int(pal["on_secondary_container"]))
            mark.setPadding(_dp(10), _dp(10), _dp(10), _dp(10))
            plates = getattr(self, "_m3e_icon_plates", None)
            if plates is None:
                plates = self._m3e_icon_plates = []
            plates.append((plate_bg, mark))
            head.addView(mark, owner.params(40, 40))
        else:
            self.tint_icon(mark, "onTonal")
            self.back(mark, "tonal", _dp(14))
            mark.setPadding(_dp(10), _dp(10), _dp(10), _dp(10))
            head.addView(mark, owner.params(44, 44))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.heavy_label(16 if is_m3e else 17, "text", True)
        name.setText(manifest.get("name") or module_id)
        column.addView(name)
        what = self.summary(manifest)
        version = manifest.get("version")
        second = self.label(13, "textSecondary")
        second.setSingleLine(False)
        second.setMaxLines(2)
        second.setText(" · ".join(part for part in (version and "v" + str(version), what) if part))
        column.addView(second)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(12 if is_m3e else 14))
        head.addView(column, place)
        title = manifest.get("name") or module_id
        if has_menu:
            gear = self.icon_button(("msg_settings",), tr("Настройки модуля «%s»") % title,
                                    lambda: self.open_module(module_id))
            head.addView(gear, owner.params(40, 40))
        else:
            head.addView(self.chevron(), owner.params(20, 20))
            if not is_m3e:
                head.setBackground(owner.selector(_dp(self.look.card_radius)))
            head.setContentDescription(tr("Настройки модуля «%s»") % title)
            self.click(head, self.open_module, module_id)
        plate.addView(head, Params(-1, -2))
        if has_menu and not self.look.divider and not is_m3e:
            line = jclass("android.view.View")(owner.context)
            line.setBackgroundColor(owner.hairline())
            at = Params(-1, max(1, _dp(1) // 2))
            at.setMargins(_dp(16), 0, _dp(16), _dp(2))
            plate.addView(line, at)
        return plate

    def chevron(self):
        arrow = jclass("android.widget.ImageView")(self.owner.context)
        self.owner.set_icon(arrow, ("msg_arrowright", "arrow_more"))
        self.tint_icon(arrow, "textSecondary")
        arrow.setLayoutParams(self.owner.params(20, 20))
        return arrow

    def open_module(self, module_id):
        self.owner.push(ModuleScreen(self.owner, module_id, None))

    def open_list(self):
        self.owner.push(ModulesScreen(self.owner))


SKIP_IN_SBM = ("__pycache__",)


def pack_module(host, module_id, cache):
    """The installed module as a .sbm in the app's cache: its folder zipped, without Python's compiled files."""
    import os
    import re
    import zipfile
    folder = host.folder(module_id)
    manifest = host.manifest(module_id) or {}
    if not os.path.isfile(os.path.join(folder, "module.json")):
        raise ValueError("no module.json")
    out_dir = os.path.join(cache, "succubus_share")
    os.makedirs(out_dir, exist_ok=True)
    for old in os.listdir(out_dir):  # the last one sent is not needed any more
        if old.endswith(".sbm"):
            try:
                os.remove(os.path.join(out_dir, old))
            except OSError:
                pass
    name = re.sub(r"[^\w.-]+", "_", "%s-%s" % (module_id, manifest.get("version") or "")).strip("_-")
    path = os.path.join(out_dir, name + ".sbm")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for top, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_IN_SBM)
            for file in sorted(files):
                if file.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(top, file)
                archive.write(full, os.path.relpath(full, folder).replace(os.sep, "/"))
    return path


def send_file(context, path):
    """Android's share sheet with the file: Telegram's own chats are in it."""
    Intent = jclass("android.content.Intent")
    application = jclass("org.telegram.messenger.ApplicationLoader").getApplicationId()
    uri = jclass("androidx.core.content.FileProvider").getUriForFile(context, application + ".provider",
                                                                    jclass("java.io.File")(path))
    intent = Intent(Intent.ACTION_SEND)
    intent.setType("application/octet-stream")
    intent.putExtra(Intent.EXTRA_STREAM, uri)
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    chooser = Intent.createChooser(intent, tr("Поделиться модулем"))
    chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    context.startActivity(chooser)
