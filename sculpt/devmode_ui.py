# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The developer screen: which features hide behind a mode, experimental features and the tools for feedback."""

from android_utils import copy_to_clipboard
from java import jclass

from . import dev_gates, devmode
from .common import _log
from .ext_ui import ExtScreen
from .i18n import tr
from .settings_ui import LookScreen


class DevScreen(LookScreen):
    """Tools behind developer mode. The mode itself is switched in Settings, Player part, so the root's rows
    never go stale behind this screen; Advanced mode stays in the Mornye part of the root."""

    LINK = "dev"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Для разработчика"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def show(self):
        self.clear_body()
        if not devmode.is_on(self.plugin):
            # reachable only through a link while the mode is off
            self.note(self.body, tr("Режим разработчика выключен."))
            return
        self.note(self.body, tr("Режим разработчика выключается в настройках плеера, в части «Плеер»."))

        if dev_gates.shown(self.plugin, "modules_debug"):
            self.section(self.body, tr("Настройки для опытных"))
            self.switch_item(tr("Отладочные аддоны"),
                             tr("Отладочные части модулей следят за каждым кадром приложения и замедляют его."),
                             self.plugin.get_setting("modules_debug", False), self.debug_changed)

        self.section(self.body, tr("Экспериментальные функции"))
        self.note(self.body, tr("Что прятать, решает автор плеера в файле sculpt/dev_gates.py."))
        for gate_id in dev_gates.GATES:
            title = dev_gates.TITLES.get(gate_id, gate_id)
            status = self.status(dev_gates.level(gate_id))
            if dev_gates.by_module(gate_id):
                status += " " + tr("Модуль пока не спрашивает плеер.")
            self.item_row(self.body, tr(title), status)
        for feature_id in sorted(devmode.FEATURES):
            title, hint = devmode.FEATURES[feature_id]
            key = devmode.FEATURE_PREFIX + feature_id
            self.switch_item(tr(title), tr(hint) if hint else None, self.plugin.get_setting(key, False),
                             lambda value, k=key: self.save(k, bool(value)))

        self.section(self.body, tr("Обновления"))
        self.switch_item(tr("Предварительные версии"),
                         tr("Предлагать pre-release сборки, когда плеер научится обновляться с GitHub."),
                         self.plugin.get_setting(devmode.PRERELEASE, False),
                         lambda value: self.save(devmode.PRERELEASE, bool(value)))

        self.section(self.body, tr("Журнал и отладка"))
        self.tool(tr("Скопировать сведения о плеере"), ("msg_info",), self.copy_info)
        self.tool(tr("Скопировать конец журнала"), ("msg_copy", "msg_link"), self.copy_log)
        self.tool(tr("Скопировать путь к журналу"), ("msg_link", "msg_copy"), self.copy_log_path)
        self.tool(tr("Очистить журнал"), ("msg_reset", "msg_retry"), self.clear_log)
        self.tool(tr("Перезапустить модули"), ("msg_retry", "msg_reset"), self.reload_modules)
        self.tool(tr("Очистить кэш плеера"), ("msg_reset", "msg_retry"), self.ask_clear_cache)
        from . import profiler
        self.note(self.body, (tr("Замеры скорости сейчас включены.") if profiler.enabled()
                              else tr("Замеры скорости сейчас выключены.")) + " "
                  + tr("Они включаются через adb: adb shell setprop log.tag.SculptProfile VERBOSE, "
                       "затем перезапуск плагина."))

    @staticmethod
    def status(value):
        if value == dev_gates.ADVANCED:
            return tr("Показывается только в расширенном режиме.")
        if value == dev_gates.DEV:
            return tr("Показывается только в режиме разработчика.")
        return tr("Показывается всем.")

    def switch_item(self, title, hint, value, changed):
        switch = self.switch(bool(value), changed, title)
        self.item_row(self.body, title, hint, trailing=switch)

    def tool(self, title, icons, action):
        self.item_row(self.body, title, None, action=lambda *_: self.run(action), icons=icons)

    def run(self, action):
        try:
            action()
        except Exception as e:
            _log("devmode: %s failed: %r" % (getattr(action, "__name__", action), e))
            self.say(tr("Инструмент не сработал: %s") % e)

    def debug_changed(self, on):
        self.plugin.set_setting("modules_debug", bool(on))
        self.say(tr("Применится после перезапуска плагина или модуля."), "info")

    def copy_info(self):
        copy_to_clipboard(devmode.info_text(self.plugin))
        self.say(tr("Сведения скопированы"), "info")

    def copy_log(self):
        tail = devmode.log_tail()
        if not tail:
            self.say(tr("Журнал пока пуст."), "info")
            return
        copy_to_clipboard(tail)
        self.say(tr("Конец журнала скопирован"), "info")

    def copy_log_path(self):
        path = devmode.log_path()
        if path is None:
            self.say(tr("Журнал пока пуст."), "info")
            return
        copy_to_clipboard(path)
        self.say(tr("Путь к журналу скопирован"), "info")

    def clear_log(self):
        devmode.clear_log()
        self.say(tr("Журнал очищен"), "info")

    def reload_modules(self):
        count = devmode.reload_modules(self.plugin)
        if count is None:
            self.say(tr("Модули не запустились: подробности в журнале плагина."), "info")
            return
        self.say(tr("Модули перезапущены: %d") % count, "info")

    def ask_clear_cache(self):
        from .ext_ui import ButtonClick
        builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(self.owner.context)
        builder.setTitle(tr("Очистить кэш плеера?"))
        builder.setMessage(tr("Обложки, тексты и другие временные файлы плеера будут удалены, "
                              "плеер скачает их заново."))
        builder.setPositiveButton(tr("Удалить файлы"), ButtonClick(lambda: self.run(self.clear_cache)))
        builder.setNegativeButton(tr("Отмена"), ButtonClick(None))
        builder.create().show()

    def clear_cache(self):
        freed = devmode.clear_cache()
        self.say(tr("Кэш очищен: %.1f МБ") % (freed / 1048576.0), "info")
