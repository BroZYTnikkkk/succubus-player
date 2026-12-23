# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The developer screen: experimental features, the settings for the curious and the tools for feedback."""

from android_utils import copy_to_clipboard
from java import jclass

from . import devmode
from .common import PLUGIN_ID, _log, sculpt_method
from .ext_ui import ExtScreen
from .i18n import tr
from .settings_ui import LookScreen


class DevScreen(LookScreen):
    """Everything behind developer mode, gathered on one screen: what was spread over Sound and Modules too."""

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
        on = devmode.is_on(self.plugin)
        self.switch_item(tr("Режим разработчика"),
                         tr("Открывает недоработанные функции, лишние для обычного пользователя настройки "
                            "и инструменты для отладки."), on, self.dev_changed, "dev_mode")
        if not on:
            self.note(self.body, tr("Значения настроек ниже сохраняются, пока режим выключен."))
            self.m3e_segment_body()
            return

        self.section(self.body, tr("Настройки для опытных"))
        self.switch_item(tr("Расширенный режим"),
                         tr("Форматы и качество, порядок сервисов, репозитории и журналы расширений."),
                         self.plugin.get_setting("advanced_mode", False), self.advanced_changed, "advanced_mode")
        self.switch_item(tr("Отладка модулей"),
                         tr("Отладочные части модулей следят за каждым кадром приложения и замедляют его."),
                         self.plugin.get_setting("modules_debug", False), self.debug_changed, "modules_debug")

        self.section(self.body, tr("Экспериментальные функции"), link="experiments")
        items = devmode.switches(self.plugin)
        if not items:
            self.note(self.body, tr("Сейчас экспериментальных функций нет."))
        for title, hint, value, flip in items:
            self.switch_item(tr(title), tr(hint) if hint else None, value,
                             lambda on, flip=flip: self.run(lambda: flip(bool(on))))

        self.section(self.body, tr("Журнал и отладка"))
        self.tool(tr("Сообщить о баге"), ("msg_report", "msg_info"), self.copy_report)
        self.tool(tr("Скопировать сведения о плеере"), ("msg_info",), self.copy_info)
        self.tool(tr("Скопировать конец журнала"), ("msg_copy", "msg_link"), self.copy_log)
        self.tool(tr("Скопировать путь к журналу"), ("msg_link", "msg_copy"), self.copy_log_path)
        self.tool(tr("Очистить журнал"), ("msg_reset", "msg_retry"), self.clear_log)
        self.tool(tr("Перезапустить модули"), ("msg_retry", "msg_reset"), self.reload_modules)
        self.tool(tr("Перезапустить плагин"), ("msg_retry", "msg_reset"), self.restart_plugin)
        self.tool(tr("Очистить кэш плеера"), ("msg_reset", "msg_retry"), self.ask_clear_cache)
        from . import profiler
        self.switch_item(tr("Замеры скорости"),
                         tr("Пишет в журнал, сколько времени уходит на хуки и списки. Замедляет плеер. "
                            "Включается со следующего запуска плагина."),
                         self.plugin.get_setting(profiler.SETTING, False), self.profiler_changed, profiler.SETTING)
        self.note(self.body, tr("Замеры скорости сейчас включены.") if profiler.enabled()
                  else tr("Замеры скорости сейчас выключены."))
        self.m3e_segment_body()

    def switch_item(self, title, hint, value, changed, link=None):
        switch = self.switch(bool(value), changed, title)
        self.item_row(self.body, title, hint, trailing=switch, link=link)

    def tool(self, title, icons, action):
        """A row that runs action; its link is the action's name (dev.copy_log)."""
        self.item_row(self.body, title, None, action=lambda *_: self.run(action), icons=icons, link=action.__name__)

    def run(self, action):
        try:
            action()
        except Exception as e:
            _log("devmode: %s failed: %r" % (getattr(action, "__name__", action), e))
            self.say(tr("Инструмент не сработал: %s") % e)

    def dev_changed(self, on):
        self.plugin.set_setting(devmode.DEV_MODE, bool(on))
        self.say(tr("Режим разработчика включён") if on else tr("Режим разработчика выключен"), "info")
        self.show()

    def advanced_changed(self, on):
        self.save("advanced_mode", bool(on))
        self.say(tr("Расширенный режим включён") if on else tr("Расширенный режим выключен"), "info")

    def debug_changed(self, on):
        self.plugin.set_setting("modules_debug", bool(on))
        self.say(tr("Применится после перезапуска плагина или модуля."), "info")

    def profiler_changed(self, on):
        from . import profiler
        self.plugin.set_setting(profiler.SETTING, bool(on))
        self.say(tr("Применится после перезапуска плагина или модуля."), "info")

    def copy_report(self):
        copy_to_clipboard(devmode.bug_report(self.plugin))
        self.say(tr("Сведения и конец журнала скопированы: вставь их в сообщение авторам."), "info")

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

    def restart_plugin(self):
        """Off and on again: the player closes, the song plays on (Twentis 2026-12-23, P-233)."""
        restart = sculpt_method("sculpt.Again", "restart")
        if restart is None:
            raise RuntimeError("sculpt.dex")
        restart.invoke(None, self.owner.context, PLUGIN_ID, tr("Плагин перезапущен"))

    def ask_clear_cache(self):
        from .sheets import confirm
        confirm(self.owner.context, tr("Очистить кэш плеера?"),
                tr("Обложки, тексты и другие временные файлы плеера будут удалены, плеер скачает их заново."),
                tr("Удалить файлы"), lambda: self.run(self.clear_cache), owner=self.owner,
                icons=("msg_clear", "msg_delete"), danger=True)

    def clear_cache(self):
        freed = devmode.clear_cache()
        self.say(tr("Кэш очищен: %.1f МБ") % (freed / 1048576.0), "info")
