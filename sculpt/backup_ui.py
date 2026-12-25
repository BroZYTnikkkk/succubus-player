# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Plain skeleton UI for backups (ROADMAP P-21): Settings -> Backup screen (ExtScreen) and the restore selection
sheet (sculpt/sheets.py, works both from Settings and when tapping a backup file in a Telegram chat)."""

import os
import threading

from android_utils import run_on_ui_thread
from java import jclass
from ui.bulletin import BulletinHelper

from . import backup
from .common import _dp, _log
from .ext_ui import ExtScreen
from .i18n import plural, tr
from .sheets import Sheet, confirm, drawable, rounded, with_alpha


def _count_label(n, one, few, many):
    return "%d %s" % (n, plural(n, tr(one), tr(few), tr(many)))


def _part_title(part_id, module_name=None):
    if part_id.startswith(backup.MOD_SETTING_PREFIX):
        return module_name or part_id[len(backup.MOD_SETTING_PREFIX):]
    return {
        backup.PART_LOOK: tr("Вид и дизайн"),
        backup.PART_PLAYER: tr("Настройки плеера"),
        backup.PART_MODULES: tr("Установленные модули"),
        backup.PART_QUEUES: tr("Очереди"),
        backup.PART_FAVORITES: tr("Любимое"),
        backup.PART_PLAYLISTS: tr("Плейлисты"),
        backup.PART_HIDDEN: tr("Скрытые песни"),
        backup.PART_HISTORY: tr("История и статистика"),
    }.get(part_id, part_id)


def _part_subtitle(part_id, counts, module_count=None):
    if part_id.startswith(backup.MOD_SETTING_PREFIX):
        n = int(module_count or 0)
        return _count_label(n, "настройка", "настройки", "настроек") if n else tr("По умолчанию")
    if part_id == backup.PART_LOOK:
        n, own = int(counts.get(backup.PART_LOOK) or 0), int(counts.get("themes") or 0)
        head = _count_label(n, "настройка", "настройки", "настроек") if n else tr("По умолчанию")
        return "%s, %s" % (head, _count_label(own, "тема", "темы", "тем")) if own else head
    if part_id == backup.PART_PLAYER:
        n = int(counts.get(backup.PART_PLAYER) or 0)
        return _count_label(n, "настройка", "настройки", "настроек") if n else tr("По умолчанию")
    if part_id == backup.PART_MODULES:
        n = int(counts.get(backup.PART_MODULES) or 0)
        if not n:
            return tr("Не установлены")
        names = counts.get("module_names") or []
        head = _count_label(n, "модуль", "модуля", "модулей")
        return "%s: %s" % (head, ", ".join(names)) if names else head
    if part_id == backup.PART_QUEUES:
        n = int(counts.get(backup.PART_QUEUES) or 0)
        return _count_label(n, "очередь", "очереди", "очередей") if n else tr("Пока пусто")
    if part_id in (backup.PART_FAVORITES, backup.PART_HIDDEN):
        n = int(counts.get(part_id) or 0)
        return _count_label(n, "песня", "песни", "песен") if n else tr("Пока пусто")
    if part_id == backup.PART_PLAYLISTS:
        n = int(counts.get(backup.PART_PLAYLISTS) or 0)
        tg = int(counts.get("telegram_songs") or 0)
        pieces = []
        if n:
            pieces.append(_count_label(n, "плейлист", "плейлиста", "плейлистов"))
        if tg:
            pieces.append(tr("из Telegram: %d") % tg)
        return ", ".join(pieces) if pieces else tr("Пока пусто")
    if part_id == backup.PART_HISTORY:
        hist = int(counts.get("history") or 0)
        songs = int(counts.get("stats_songs") or 0)
        days = int(counts.get("stats_days") or 0)
        pieces = []
        if hist:
            pieces.append(_count_label(hist, "запись", "записи", "записей"))
        if songs:
            pieces.append(_count_label(songs, "песня в статистике", "песни в статистике", "песен в статистике"))
        if days:
            pieces.append(_count_label(days, "день", "дня", "дней"))
        return ", ".join(pieces) if pieces else tr("Пока пусто")
    return ""


def _drop_temp(path):
    if not path:
        return
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _show_notice(plugin, text, kind="info"):
    player = getattr(plugin, "player", None)
    if player is not None and getattr(player, "sheet", None) is not None:
        try:
            plugin.bulletin(player.sheet, kind, text)
            return
        except Exception:
            pass
    if kind == "error":
        BulletinHelper.show_error(text)
    elif kind == "success":
        BulletinHelper.show_success(text)
    else:
        BulletinHelper.show_info(text)


# -- Restore selection sheet (used from both Settings and tapping a backup file in a Telegram chat) -----------

def _check_row(sheet, container, title, subtitle, checked, on_change):
    """Checkbox row inside a Sheet, copied from sculpt/selection.py:671-707."""
    # DESIGN: align checkbox style, spacing and section headers with the rest of sheets.py
    context = sheet.context
    colors = sheet.colors
    m3e_on = bool(sheet.m3e)
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    row = LinearLayout(context)
    row.setOrientation(0)
    row.setGravity(16)
    row.setPadding(_dp(14 if m3e_on else 12), _dp(10 if m3e_on else 8), _dp(14 if m3e_on else 12), _dp(10 if m3e_on else 8))

    box = jclass("android.widget.ImageView")(context)
    box.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
    box.setPadding(_dp(2), _dp(2), _dp(2), _dp(2))
    row.addView(box, Params(_dp(22), _dp(22)))

    texts = LinearLayout(context)
    texts.setOrientation(1)
    texts.setPadding(_dp(14), 0, 0, 0)
    head = sheet.label(15, colors.text)
    head.setText(title)
    texts.addView(head)
    if subtitle:
        sub = sheet.label(13, colors.gray)
        sub.setText(subtitle)
        texts.addView(sub)
    row.addView(texts, Params(0, -2, 1.0))

    tick = drawable(context, ("msg_check_s", "msg_check", "checkbig"))

    def paint(on):
        if on:
            box.setBackground(rounded(colors.accent, _dp(7 if m3e_on else 6)))
            if tick is not None:
                tick.setTint(colors.on_accent)
                box.setImageDrawable(tick)
        elif m3e_on:
            box.setBackground(rounded(colors.surface_highest, _dp(7)))
            box.setImageDrawable(None)
        else:
            box.setBackground(rounded(0, _dp(6), _dp(2), with_alpha(colors.text, 110)))
            box.setImageDrawable(None)

    state = [bool(checked)]
    paint(state[0])

    def flipped():
        state[0] = not state[0]
        paint(state[0])
        on_change(state[0])

    if m3e_on:
        from .sheets import pressable
        pressable(row, colors.plate, _dp(16), with_alpha(colors.text, 34))
    sheet.click(row, flipped)
    top = 6 if (m3e_on and container.getChildCount()) else (4 if container.getChildCount() else 0)
    container.addView(row, sheet.params(-1, -2, top=top))


def open_restore_sheet(context, plugin, info, temp_path=None, owner=None, on_done=None, from_chat=False):
    """Shows ONLY the parts present in the backup file (all ticked by default), then confirms with danger=True.
    from_chat: the file may be someone else's, so modules (they are code) start unticked."""
    # DESIGN: refine layout of backup metadata header, part list, and per-module settings grouping
    sheet = Sheet(context, owner)
    sheet.icon(("msg_archive", "msg_download"))
    sheet.title(tr("Восстановить из копии"))

    meta = []
    when = backup.format_date(info.get("created_at"))
    if when:
        meta.append(when)
    if info.get("app_version"):
        meta.append(tr("версия %s") % info["app_version"])
    if meta:
        sheet.text(" · ".join(meta) + "\n" + tr("Выбери, какие части заменить. Снятые останутся как есть."))
    else:
        sheet.text(tr("Выбери, какие части заменить. Снятые останутся как есть."))

    counts = info.get("counts") or {}
    mod_settings = info.get("module_settings") or []
    selected = {}
    ordered_items = []  # (part_id, title, subtitle)

    column = jclass("android.widget.LinearLayout")(context)
    column.setOrientation(1)

    for part_id in backup.PART_ORDER:
        if part_id not in (info.get("parts") or ()):
            continue
        title = _part_title(part_id)
        sub = _part_subtitle(part_id, counts)
        ticked = not (from_chat and part_id == backup.PART_MODULES)
        selected[part_id] = ticked
        ordered_items.append((part_id, title, sub))
        _check_row(sheet, column, title, sub, ticked, lambda on, pid=part_id: selected.__setitem__(pid, on))

    if mod_settings:
        # DESIGN: subsection header style inside restore sheet
        head = sheet.label(13, sheet.colors.accent, bold=True)
        head.setText(tr("Настройки модулей"))
        head.setPadding(_dp(12), _dp(12), _dp(12), _dp(4))
        column.addView(head, sheet.params(-1, -2))
        for item in mod_settings:
            pid = backup.mod_setting_part(item["id"])
            title = _part_title(pid, item["name"])
            sub = _part_subtitle(pid, counts, item["count"])
            selected[pid] = True
            ordered_items.append((pid, title, sub))
            _check_row(sheet, column, title, sub, True, lambda on, p=pid: selected.__setitem__(p, on))

    sheet.view(column, top=12)

    proceeded = [False]

    def on_sheet_close():
        if not proceeded[0]:
            _drop_temp(temp_path)

    sheet.on_close = on_sheet_close

    def ask_confirm():
        chosen = [pid for pid, _, _ in ordered_items if selected.get(pid)]
        if not chosen:
            _show_notice(plugin, tr("Выбери хотя бы одну часть для восстановления."))
            return
        proceeded[0] = True
        sheet.close()

        lines = ["• %s (%s)" % (title, sub) if sub else "• %s" % title
                 for pid, title, sub in ordered_items if selected.get(pid)]
        summary = tr("Текущие данные в выбранных частях будут заменены:\n\n%s\n\nНевыбранные части останутся как есть.") % "\n".join(lines)
        summary += "\n\n" + tr("Перед заменой текущие данные сохранятся отдельной копией в Загрузках.")
        if backup.PART_LOOK in chosen and counts.get("themes"):
            summary += "\n\n" + tr("Твои темы не пропадут: темы из копии встанут рядом с ними.")
        if backup.PART_MODULES in chosen:
            summary += "\n\n" + tr("Модули — это программы: они получат доступ к аккаунту Telegram. Ставь их только из своей "
                                   "копии или от того, кому доверяешь.")

        confirmed = [False]

        def run_restore():
            confirmed[0] = True
            _show_notice(plugin, tr("Восстанавливаю…"))

            def work():
                try:
                    result = backup.restore(info["path"], chosen, plugin)
                except Exception as e:
                    _log("backup restore: %s" % e)
                    message = str(e) if isinstance(e, backup.BackupError) else (tr("Не удалось восстановить: %s") % e)
                    run_on_ui_thread(lambda: _show_notice(plugin, message, "error"))
                    return
                finally:
                    _drop_temp(temp_path)

                def finish():
                    try:
                        message = backup.apply_restored(plugin, result)
                        _show_notice(plugin, message, "success")
                        if on_done is not None:
                            on_done()
                    except Exception as e:
                        plugin.report("backup apply", e)

                run_on_ui_thread(finish)

            threading.Thread(target=work, name="sculpt-backup-restore", daemon=True).start()

        confirm_sheet = confirm(
            context,
            tr("Заменить данные?"),
            summary,
            tr("Восстановить"),
            run_restore,
            owner=owner,
            icons=("msg_archive", "msg_warning"),
            danger=True,
            long_text=True,
        )
        confirm_sheet.on_close = lambda: (not confirmed[0]) and _drop_temp(temp_path)

    sheet.button(tr("Восстановить выбранное"), ask_confirm, kind="primary", close=False)
    sheet.button(tr("Отмена"), None, kind="tonal")
    sheet.show()


def open_chat_backup(plugin, path, name, activity):
    """Entry point when tapping succubus-backup-*.zip in a Telegram chat (OpenFileHook)."""
    def work():
        try:
            info = backup.inspect(path)
        except Exception as e:
            _log("backup chat inspect %s: %s" % (name, e))
            message = str(e) if isinstance(e, backup.BackupError) else (tr("Не удалось открыть копию: %s") % e)
            run_on_ui_thread(lambda: _show_notice(plugin, message, "error"))
            return

        def show():
            ctx = activity
            if ctx is None:
                try:
                    from client_utils import get_last_fragment
                    ctx = get_last_fragment().getParentActivity()
                except Exception:
                    ctx = None
            if ctx is None:
                return
            open_restore_sheet(ctx, plugin, info, temp_path=None, owner=getattr(plugin, "player", None), from_chat=True)

        run_on_ui_thread(show)

    threading.Thread(target=work, name="sculpt-backup-inspect", daemon=True).start()


# -- Settings -> Backup screen --------------------------------------------------------------------------------

class BackupScreen(ExtScreen):
    """Settings -> Backup: create a selectable-parts backup, share it, or pick a backup file to restore."""

    LINK = "backup"

    def __init__(self, owner):
        super().__init__(owner, tr("Резервная копия"))
        self.plugin = owner.plugin
        self.summary = None
        self.selected = {}  # part_id -> bool, initialized to all True on load
        self.busy = False
        self.last_created = None
        self.page()
        self.start_body()
        self.load()

    def load(self):
        self.clear_body()
        self.note(self.body, tr("Читаю данные…"), top=12)
        self.run(lambda _: backup.current_summary(self.plugin), self.loaded, self.load_failed)

    def load_failed(self, text):
        self.clear_body()
        self.note(self.body, tr("Не удалось прочитать данные: %s") % text, top=12)

    def loaded(self, summary):
        self.summary = summary
        # Tick every available part by default (keep user's unticks across refreshes)
        for part_id in backup.PART_ORDER:
            if part_id == backup.PART_MODULES and not (summary.get("modules") or []):
                self.selected.pop(part_id, None)
                continue
            self.selected.setdefault(part_id, True)
        for item in summary.get("module_settings") or []:
            self.selected.setdefault(backup.mod_setting_part(item["id"]), True)
        self.show()

    def show(self):
        self.clear_body()
        summary = self.summary
        if summary is None:
            return
        counts = summary.get("counts") or {}
        modules = summary.get("modules") or []
        mod_settings = summary.get("module_settings") or []
        display_counts = dict(counts)
        display_counts["module_names"] = [m["name"] for m in modules]

        # DESIGN: top explanation card / note and layout of create vs restore sections
        self.note(self.body, tr("Резервная копия сохраняется одним файлом в Загрузки. Личные ключи, пароли, адреса "
                                "серверов и подключение Mornye Link в копию не попадают."), top=4)

        self.section(self.body, tr("Что сохранить"))
        for part_id in backup.PART_ORDER:
            if part_id == backup.PART_MODULES and not modules:
                continue
            title = _part_title(part_id)
            sub = _part_subtitle(part_id, display_counts)
            checked = bool(self.selected.get(part_id, True))
            switch = self.switch(checked, lambda on, p=part_id: self.toggled(p, on), title)
            self.item_row(self.body, title, sub, trailing=switch, link="part_%s" % part_id)

        if mod_settings:
            self.section(self.body, tr("Настройки модулей"))
            for item in mod_settings:
                pid = backup.mod_setting_part(item["id"])
                title = _part_title(pid, item["name"])
                sub = _part_subtitle(pid, display_counts, item["count"])
                checked = bool(self.selected.get(pid, True))
                switch = self.switch(checked, lambda on, p=pid: self.toggled(p, on), title)
                self.item_row(self.body, title, sub, trailing=switch, link="part_%s" % pid)

        # DESIGN: replace plain action rows with dedicated primary/tonal buttons and progress state
        self.section(self.body, tr("Создание копии"))
        self.item_row(
            self.body,
            tr("Создаю копию…") if self.busy else tr("Создать резервную копию"),
            tr("Файл succubus-backup-ГГГГММДД-ЧЧММ.zip в папке Загрузки/Succubus Player."),
            None if self.busy else (lambda: self.guarded(self.create_backup)),
            icons=("msg_archive", "msg_download"),
            link="create",
        )

        if self.last_created is not None:
            created = self.last_created
            self.item_row(
                self.body,
                tr("Поделиться последней копией"),
                "%s · %s" % (created["name"], backup.format_size(created["size"])),
                lambda: self.guarded(self.share_created, created),
                icons=("msg_share",),
                link="share",
            )

        self.section(self.body, tr("Восстановление"))
        self.item_row(
            self.body,
            tr("Восстановить из файла"),
            tr("Выбери файл копии на телефоне. Также можно нажать на файл копии прямо в чате."),
            None if self.busy else (lambda: self.guarded(self.pick_backup)),
            icons=("msg_openin", "msg_archive", "msg_download"),
            link="restore",
        )
        self.m3e_segment_body()

    def toggled(self, part_id, on):
        self.selected[part_id] = bool(on)

    def create_backup(self):
        if self.busy:
            return
        chosen = [pid for pid, on in self.selected.items() if on]
        if not chosen:
            self.say(tr("Выбери хотя бы одну часть для копии."))
            return
        self.busy = True
        self.show()

        def done(created):
            self.busy = False
            self.last_created = created
            self.show()
            self.show_created_sheet(created)

        def failed(text):
            self.busy = False
            self.show()
            self.say(text, "error")

        self.run(lambda _: backup.create(self.plugin, chosen), done, failed)

    def show_created_sheet(self, created):
        # DESIGN: polish post-creation sheet (path plate, size badge, share CTA)
        sheet = Sheet(self.owner.context, self.owner)
        sheet.icon(("msg_archive", "msg_download"))
        sheet.title(tr("Копия сохранена"))
        sheet.text(tr("%s (%s)\n\nФайл сохранён: %s\nТы можешь отправить его себе в Избранное или другу через «Поделиться».")
                   % (created["name"], backup.format_size(created["size"]), created["display_path"]))
        sheet.button(tr("Поделиться"), lambda: self.guarded(self.share_created, created), kind="primary")
        sheet.button(tr("Закрыть"), None, kind="tonal")
        sheet.show()

    def share_created(self, created):
        try:
            backup.share(self.owner.context, created)
        except Exception as e:
            _log("backup share: %s" % e)
            self.say(str(e) if isinstance(e, backup.BackupError) else (tr("Не удалось поделиться файлом: %s") % e), "error")

    def pick_backup(self):
        from . import tags
        if not tags.pick_file(self.plugin, lambda code, intent: self.guarded(self.file_picked, code, intent),
                              kinds=("application/zip", "application/x-zip-compressed", "application/octet-stream")):
            self.say(tr("Не удалось открыть выбор файла."), "error")

    def file_picked(self, result_code, intent):
        if not self.alive or result_code != -1 or intent is None:
            return
        uri = intent.getData()
        if uri is None:
            return
        self.say(tr("Читаю файл копии…"))

        def task(_):
            temp = backup.copy_uri_to_cache(uri)
            try:
                info = backup.inspect(temp)
            except Exception:
                _drop_temp(temp)
                raise
            return temp, info

        def done(pair):
            temp, info = pair
            open_restore_sheet(
                self.owner.context,
                self.plugin,
                info,
                temp_path=temp,
                owner=self.owner,
                on_done=lambda: self.alive and self.load(),
            )

        self.run(task, done, lambda text: self.say(text, "error"))
