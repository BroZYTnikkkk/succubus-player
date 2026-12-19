# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Metadata search goes through Mornye extensions (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Batch metadata check and tag search (ROADMAP P-22): list songs with empty or broken tags, search metadata for
them off the UI thread with progress and cancel, review found diffs, and write only after confirmation."""

import os
import re
import threading
import unicodedata

from android_utils import run_on_ui_thread
from java import jclass

from . import sheets, tags
from .common import UNKNOWN_ARTIST, _dp, _log
from .i18n import tr
from .music import songs_label
from .rows import RemoteRows, seconds_of
from .tag_ui import (PILL_KEYS, PILL_NAMES, background, broken, cover_missing,
                     is_file_name, is_unknown, search_metadata, search_query, tag_issues)

TRIES = 3  # extensions asked for one song
SAME_SECONDS = 5  # the same recording runs the same length, give or take this
PAGE_SIZE = 50  # rows drawn at once in the broken-tags list; "Show more" appends the next page


def _needs_fill(key, value, artist, path):
    """Whether a tag field is empty or looks broken/placeholder and should accept a value from metadata search."""
    text = str(value or "").strip()
    if text in ("", "0", "0/0"):
        return True
    if broken(text) or is_unknown(text):
        return True
    if key == "artist" and text == UNKNOWN_ARTIST:
        return True
    return key == "title" and is_file_name(text, artist, path)


def propose_changes(track, before, item, covers=None, check_disk=True):
    """Computes (changes, cover_url) for track from a found service item, touching only empty or broken fields."""
    path = (track or {}).get("path") or ""
    artist = str((before or {}).get("artist") or "")
    found = tags.from_item(item or {})
    changes = {}
    for key in PILL_KEYS:
        if key == "cover":
            continue
        candidate = str(found.get(key) or "").strip()
        if not candidate:
            continue
        current = str((before or {}).get(key) or "").strip()
        if candidate != current and _needs_fill(key, current, artist, path):
            changes[key] = candidate
    cover_url = None
    raw_cover = str((item or {}).get("cover_url") or "").strip()
    if raw_cover and cover_missing(covers, path, check_disk=check_disk):
        cover_url = raw_cover
    return changes, cover_url


def _words(text):
    """The words of a title or a name to compare: no case, accents, brackets' "feat." or punctuation."""
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r"\w+", text.replace("_", " "))) - {"feat", "ft", "featuring", "the", "and", "mp3", "flac", "m4a"}


def sure_match(track, before, item):
    """Whether a found item is surely this very song: its length, title and author all agree with what the file says
    (its tags, or its name where they are empty or broken). Only such a find is ticked for writing by itself: the
    old tags cannot be brought back."""
    length = int((track or {}).get("duration") or 0)
    found_length = int((item or {}).get("duration_ms") or 0) // 1000
    if not length or not found_length or abs(length - found_length) > SAME_SECONDS:
        return False
    stem = os.path.splitext(os.path.basename(track.get("path") or ""))[0]

    def known(key):
        text = str((before or {}).get(key) or track.get(key) or "").strip()
        return "" if not text or text == UNKNOWN_ARTIST or is_unknown(text) or broken(text) else text

    title = _words(known("title")) | _words(stem)
    wanted = _words(re.sub(r"[(\[].*?[)\]]", " ", item.get("name") or "")) or _words(item.get("name"))
    if not wanted or len(wanted & title) < 0.75 * len(wanted):
        return False
    artist = _words(known("artist")) or _words(stem)
    return bool(_words(item.get("artists")) & artist)


def format_diff(before, changes, cover_url):
    """Human-readable before -> after lines for a proposal row."""
    lines = []
    for key in PILL_KEYS:
        if key == "cover":
            if cover_url:
                lines.append("%s: %s" % (PILL_NAMES["cover"], tr("добавить новую")))
            continue
        if key not in changes:
            continue
        old = str((before or {}).get(key) or "").strip() or tr("пусто")
        if len(old) > 36:
            old = old[:36] + "…"
        new = str(changes[key])
        if len(new) > 48:
            new = new[:48] + "…"
        lines.append("%s: %s → %s" % (PILL_NAMES.get(key, key), old, new))
    return "\n".join(lines)


def collect_broken(data, check_disk=True):
    """Songs from data.tracks whose tags need a look, newest added first. Call off the UI thread when check_disk=True."""
    entries = []
    covers = data.covers
    for track in list(data.tracks):
        issues = tag_issues(track, covers, check_disk=check_disk)
        if issues:
            entries.append((track, issues))
    entries.sort(key=lambda pair: (-int(pair[0].get("added") or 0), (pair[0].get("title") or "").casefold()))
    return entries


def _row_subtitle(track, issues):
    artist = (track.get("artist") or "").strip()
    problems = ", ".join(issues)
    if artist and artist != UNKNOWN_ARTIST and not is_unknown(artist):
        return "%s · %s" % (artist, problems)
    return problems


class BatchTagScreen(RemoteRows):
    """Songs with empty or broken tags: tap one for TagScreen, or run batch metadata search and review before saving."""

    def __init__(self, owner):
        super().__init__(owner, tr("Проверить теги"))
        self.mode = "list"  # list | searching | review | saving
        self.entries = []
        self.shown_count = PAGE_SIZE
        self.proposals = []
        self.found = []  # what the running search has got so far
        self.search_total = 0
        self.search_done = 0
        self.search_stopped = False
        self.not_found = 0
        self.stop_event = None
        self.progress_title = None
        self.progress_detail = None
        self.progress_bar = None
        self.apply_button = None
        self.access_asked = False
        self.pending_access = []
        self.saved_so_far = []
        self.errors_so_far = []
        self.page()
        self.start_body()
        self.note(self.body, tr("Загружаю…"))
        self.refresh()

    def back_pressed(self):
        """Back stops an active batch job or leaves review back to the broken-tags list."""
        if self.mode in ("searching", "saving"):
            self.stop_work()
            return True
        if self.mode == "review":
            self.mode = "list"
            self.proposals = []
            self.refresh()
            return True
        return False

    def refresh(self):
        if not self.alive or self.mode != "list":
            return
        data = self.owner.data
        background(lambda: collect_broken(data, check_disk=True), self.loaded,
                   lambda text: self.alive and self.say(tr("Не получилось проверить теги: %s") % text))

    def loaded(self, entries):
        if not self.alive or self.mode != "list":
            return
        self.entries = entries
        if self.shown_count < PAGE_SIZE:
            self.shown_count = PAGE_SIZE
        self.draw_list()

    # -- list mode

    def draw_list(self):
        self.clear_body()
        self.apply_button = None
        total = len(self.entries)
        self.set_subtitle(songs_label(total) if total else "")
        if not total:
            self.note(self.body, tr("Все песни в медиатеке с тегами: проверять нечего."), size=15, top=16)
            return
        # DESIGN: batch action bar placement, spacing, and optional folder/issue filters
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        button = self.pill(tr("Найти теги для всех"), True, self.start_search)
        button.setContentDescription(tr("Найти теги для всех песен в списке"))
        place = Params(-1, _dp(44))
        place.setMargins(_dp(20), _dp(8), _dp(20), _dp(4))
        self.body.addView(button, place)
        if getattr(self.owner.plugin, "extensions", None) is None:
            self.note(self.body, tr("Подсказки из сервисов — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."), size=13, top=4)
        else:
            self.note(self.body, tr("Нажми на песню, чтобы поправить её теги вручную, или запусти поиск для всех: перед записью покажем изменения."), size=13, top=4)
        # DESIGN: broken-tag song row styling (issue chips/badges instead of plain subtitle text)
        plate = self.card(self.body, tr("Песни для проверки"))
        visible = self.entries[:self.shown_count]
        owner = self.owner
        for track, issues in visible:
            path = track["path"]
            cover = owner.cover_view(self.look.row_radius, 44)
            owner.bind_cover(cover, path, 44)
            title = track.get("title") or os.path.basename(path)
            self.item_row(plate, title, _row_subtitle(track, issues), lambda p=path: owner.edit_tags(p), image=cover)
        left = total - len(visible)
        if left > 0:
            more = self.pill(tr("Показать ещё (%d)") % left, False, self.show_more)
            place = Params(-2, -2)
            place.setMargins(_dp(20), _dp(12), _dp(20), 0)
            self.body.addView(more, place)

    def show_more(self):
        self.shown_count += PAGE_SIZE
        self.draw_list()

    # -- progress panel (shared by searching and saving)

    def draw_progress(self, heading, detail, done, total):
        self.clear_body()
        self.apply_button = None
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        # DESIGN: progress card layout and stop button styling during batch search/save
        if self._is_m3e():
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            plate = jclass("android.widget.LinearLayout")(owner.context)
            plate.setOrientation(1)
            plate.setPadding(0, _dp(4), 0, _dp(4))
            bg = jclass("android.graphics.drawable.GradientDrawable")()
            bg.setShape(0)
            bg.setStroke(0, 0)
            bg.setCornerRadius(float(_dp(20)))
            bg.setColor(int(pal["surface_mid"]))
            plate.setBackground(bg)
            plp = Params(-1, -2)
            plp.setMargins(_dp(16), _dp(12), _dp(16), 0)
            self.body.addView(plate, plp)
        else:
            plate = self.card(self.body)
        self.progress_title = self.note(plate, heading, role="text", size=16, top=12)
        self.progress_detail = self.note(plate, detail, role="textSecondary", size=13, top=4)
        bar = jclass("android.widget.ProgressBar")(owner.context, None, 16842872)  # android.R.attr.progressBarStyleHorizontal
        bar.setMax(max(1, total))
        bar.setProgress(done)
        bar.setProgressTintList(jclass("android.content.res.ColorStateList").valueOf(owner.color("accent")))
        place = Params(-1, _dp(6))
        place.setMargins(_dp(20), _dp(12), _dp(20), _dp(12))
        plate.addView(bar, place)
        self.progress_bar = bar
        stop_btn = self.pill(tr("Остановить"), False, self.stop_work)
        place = Params(-2, _dp(40))
        place.setMargins(_dp(20), _dp(4), _dp(20), _dp(12))
        plate.addView(stop_btn, place)

    def update_progress(self, heading, detail, done, total):
        if not self.alive or self.progress_title is None:
            return
        self.progress_title.setText(heading)
        self.progress_detail.setText(detail)
        self.progress_bar.setMax(max(1, total))
        self.progress_bar.setProgress(done)

    def stop_work(self):
        if self.stop_event is not None and not self.stop_event.is_set():
            self.stop_event.set()
            if self.mode == "searching":  # nothing is written yet: no need to wait for a service that hangs
                self.search_finished(list(self.found), self.search_done, self.not_found, True)
                return
            if self.progress_detail is not None:
                self.progress_detail.setText(tr("Останавливаю…"))

    # -- batch search (off UI thread)

    def start_search(self):
        if self.mode != "list" or not self.entries:
            return
        extensions = getattr(self.owner.plugin, "extensions", None)
        if extensions is None:
            self.say(tr("Подсказки из сервисов — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return
        targets = list(self.entries)
        total = len(targets)
        self.mode = "searching"
        self.proposals = []
        self.found = proposals = []
        self.search_total = total
        self.search_done = 0
        self.search_stopped = False
        self.not_found = 0
        stop = threading.Event()
        self.stop_event = stop
        self.set_subtitle(tr("Поиск…"))
        self.draw_progress(tr("Ищу теги: %d из %d") % (0, total), tr("Подготовка…"), 0, total)
        covers = self.owner.data.covers

        def worker():
            try:
                manager = extensions.get()
            except Exception as e:
                _log("batch tags: manager: %s" % e)
                msg = str(e) or type(e).__name__
                run_on_ui_thread(lambda: self.search_aborted(stop, tr("Не получилось запустить поиск: %s") % msg))
                return
            if not manager.priorities("metadata"):
                run_on_ui_thread(lambda: self.search_aborted(
                    stop, tr("Нет включённых расширений для поиска метаданных. Включи их в «Расширениях».")))
                return
            slow = set()
            for index, (track, issues) in enumerate(targets):
                if stop.is_set() or not self.alive:
                    break
                path = track["path"]
                name = track.get("title") or os.path.basename(path)
                found_count = len(proposals)
                run_on_ui_thread(lambda i=index + 1, n=name, f=found_count: self.update_progress(
                    tr("Ищу теги: %d из %d") % (i, total),
                    tr("%s · найдено: %d") % (n, f), i - 1, total))
                try:
                    before = tags.read(path)
                    query = search_query(track, before, path)
                    candidates = search_metadata(manager, query, int(track.get("duration") or 0), stop=stop,
                                                 tries=TRIES, slow=slow) if query else []
                except Exception as e:
                    _log("batch tags: search %s: %s" % (os.path.basename(path), e))
                    candidates = []
                    before = {}
                if stop.is_set() or not self.alive:
                    break
                matched = None
                sures = [sure_match(track, before, item) for item in candidates]
                for choice_idx, (item, sure) in enumerate(zip(candidates, sures)):
                    if not sure and any(sures):
                        continue  # the song itself was found: look-alikes are of no use
                    changes, cover_url = propose_changes(track, before, item, covers, check_disk=True)
                    if not changes and not cover_url:
                        continue
                    if sure or matched is None:
                        matched = {"path": path, "track": track, "issues": issues, "before": before,
                                   "item": item, "candidates": candidates, "choice": choice_idx,
                                   "changes": changes, "cover_url": cover_url, "selected": sure, "sure": sure}
                    if sure:
                        break
                run_on_ui_thread(lambda m=matched, d=index + 1, n=name: self.song_searched(stop, m, d, total, n))
            run_on_ui_thread(lambda: None if stop.is_set() else self.search_finished(
                list(proposals), self.search_done, self.not_found, False))

        threading.Thread(target=worker, name="sculpt-batch-tags", daemon=True).start()

    def song_searched(self, stop, matched, done, total, name):
        if stop.is_set() or not self.alive:
            return
        if matched is not None:
            self.found.append(matched)
        else:
            self.not_found += 1
        self.search_done = done
        self.update_progress(tr("Ищу теги: %d из %d") % (done, total),
                             tr("%s · найдено: %d") % (name, len(self.found)), done, total)

    def search_aborted(self, stop, message):
        if stop.is_set() or not self.alive:
            return
        self.stop_event = None
        self.mode = "list"
        self.say(message)
        self.draw_list()

    def search_finished(self, proposals, done, not_found, stopped):
        if not self.alive:
            return
        self.stop_event = None
        self.proposals = proposals
        self.search_done = done
        self.not_found = not_found
        self.search_stopped = stopped
        if not proposals:
            self.mode = "list"
            self.say(tr("Поиск остановлен: ничего не найдено.") if stopped else tr("Сервисы ничего не нашли для этих песен."))
            self.draw_list()
            return
        self.mode = "review"
        self.draw_review()

    # -- review mode (no files written until user confirms)

    def selected_proposals(self):
        return [p for p in self.proposals if p.get("selected")]

    def draw_review(self):
        self.clear_body()
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        found = len(self.proposals)
        self.set_subtitle(tr("найдено: %d") % found)
        summary = tr("Найдены теги: %d из %d. Проверь перед записью.") % (found, self.search_done)
        if self.not_found:
            summary += " " + tr("Не найдено: %d.") % self.not_found
        doubtful = sum(1 for p in self.proposals if not p.get("sure"))
        if doubtful:
            summary += " " + tr("Сомнительные не отмечены: %d.") % doubtful
        if self.search_stopped:
            summary += " " + tr("Поиск остановлен досрочно.")
        self.note(self.body, summary, size=14, top=8)
        # DESIGN: review quick-actions bar layout
        bar = jclass("android.widget.LinearLayout")(owner.context)
        bar.setOrientation(0)
        bar.setPadding(_dp(16), _dp(8), _dp(16), _dp(4))
        for text, action in ((tr("Выбрать всё"), lambda: self.set_all(True)),
                             (tr("Убрать всё"), lambda: self.set_all(False)),
                             (tr("К списку"), self.cancel_review)):
            at = Params(-2, -2)
            at.setMarginEnd(_dp(8))
            bar.addView(self.pill(text, False, action), at)
        scroller = jclass("android.widget.HorizontalScrollView")(owner.context)
        scroller.setHorizontalScrollBarEnabled(False)
        scroller.addView(bar)
        self.body.addView(scroller, Params(-1, -2))
        # DESIGN: proposal diff card and row layout (before -> after comparison, cover preview)
        plate = self.card(self.body, tr("Найденные теги"))
        for proposal in self.proposals:
            track = proposal["track"]
            path = proposal["path"]
            title = track.get("title") or os.path.basename(path)
            service = proposal["item"].get("service_name") or ""
            heading = "%s · %s" % (title, service) if service else title
            diff = format_diff(proposal["before"], proposal["changes"], proposal["cover_url"])
            if not proposal.get("sure"):
                item = proposal["item"]
                diff = tr("Может быть другая песня: %s") % " — ".join(
                    str(part) for part in (item.get("artists"), item.get("name")) if part) + "\n" + diff
            if proposal["cover_url"]:
                image = self.remote_image({"cover_url": proposal["cover_url"]}, size=44)
            else:
                image = owner.cover_view(self.look.row_radius, 44)
                owner.bind_cover(image, path, 44)
            toggle = self.switch(proposal["selected"], lambda on, p=proposal: self.toggle_proposal(p, on), title)
            _, _, second = self.item_row(plate, heading, diff, lambda p=proposal: self.pick_candidate(p),
                                         image=image, trailing=toggle)
            if second is not None:
                second.setMaxLines(8)
        selected = len(self.selected_proposals())
        apply_btn = self.pill(tr("Записать выбранные (%d)") % selected, True, self.confirm_apply)
        apply_btn.setContentDescription(tr("Записать найденные теги в выбранные файлы"))
        place = Params(-1, _dp(48))
        place.setMargins(_dp(20), _dp(20), _dp(20), _dp(8))
        self.body.addView(apply_btn, place)
        self.apply_button = apply_btn
        self.note(self.body, tr("Нажми на песню, чтобы выбрать другой найденный вариант. Теги записываются только после подтверждения."), size=12, top=0)

    def toggle_proposal(self, proposal, selected):
        proposal["selected"] = bool(selected)
        if self.apply_button is not None:
            self.apply_button.setText(tr("Записать выбранные (%d)") % len(self.selected_proposals()))

    def set_all(self, selected):
        for proposal in self.proposals:
            proposal["selected"] = bool(selected)
        self.draw_review()

    def cancel_review(self):
        self.mode = "list"
        self.proposals = []
        self.refresh()

    def pick_candidate(self, proposal):
        """Lets the user switch to another candidate returned by the metadata extensions for this song."""
        candidates = proposal.get("candidates") or []
        if len(candidates) <= 1:
            self.say(tr("Других вариантов сервисы не нашли."))
            return
        options = []
        for item in candidates:
            details = " · ".join(part for part in (item.get("artists"), item.get("album_name"),
                                                   str(item.get("release_date") or "")[:4],
                                                   seconds_of(item), item.get("service_name")) if part)
            options.append((item.get("name") or tr("Без названия"), details))
        title = proposal["track"].get("title") or os.path.basename(proposal["path"])
        covers = self.owner.data.covers

        def chosen(index):
            if not self.alive or self.mode != "review" or index < 0 or index >= len(candidates):
                return
            item = candidates[index]
            changes, cover_url = propose_changes(proposal["track"], proposal["before"], item, covers, check_disk=False)
            if not changes and not cover_url:
                self.say(tr("В этом варианте нет новых тегов для этой песни."))
                return
            proposal["item"] = item
            proposal["choice"] = index
            proposal["changes"] = changes
            proposal["cover_url"] = cover_url
            proposal["selected"] = proposal["sure"] = True  # the person chose it
            self.draw_review()

        sheets.pick(self.owner.context, title, options, proposal.get("choice", 0), chosen,
                    owner=self.owner, text=tr("Выбери подходящий вариант из сервисов:"),
                    icons=("menu_tag_edit", "msg_edit"))

    # -- confirmation and batch write (off UI thread)

    def confirm_apply(self):
        selected = self.selected_proposals()
        if not selected:
            self.say(tr("Отметь хотя бы одну песню."))
            return
        sheets.confirm(
            self.owner.context,
            tr("Записать теги?"),
            tr("Изменения будут записаны прямо в файлы (%s). Вернуть прежние теги будет нельзя.") % songs_label(len(selected)),
            tr("Записать"),
            lambda: self.start_save([(p, None) for p in selected], first_pass=True),
            owner=self.owner,
            icons=("menu_tag_edit", "msg_edit"),
        )

    def start_save(self, items, first_pass):
        """items: list of (proposal, fetched_cover_or_None). Writes one by one off the UI thread."""
        if not self.alive:
            return
        self.mode = "saving"
        if first_pass:
            self.access_asked = False
            self.pending_access = []
            self.saved_so_far = []
            self.errors_so_far = []
        stop = threading.Event()
        self.stop_event = stop
        total = len(items)
        self.set_subtitle(tr("Запись…"))
        self.draw_progress(tr("Записываю теги: %d из %d") % (0, total), tr("Подготовка…"), 0, total)

        def worker():
            saved = []
            need_access = []
            errors = []
            for index, (proposal, cached_cover) in enumerate(items):
                if stop.is_set() or not self.alive:
                    break
                path = proposal["path"]
                name = proposal["track"].get("title") or os.path.basename(path)
                run_on_ui_thread(lambda i=index + 1, n=name: self.update_progress(
                    tr("Записываю теги: %d из %d") % (i, total), n, i - 1, total))
                changes = dict(proposal["changes"])
                cover = cached_cover
                cover_url = proposal.get("cover_url")
                if cover is None and cover_url:
                    cover = tags.fetch_cover(cover_url)
                    if cover is None and not changes:
                        errors.append((os.path.basename(path), tr("не удалось скачать обложку")))
                        continue
                try:
                    tags.save(path, changes, cover)
                    saved.append((path, changes, bool(cover)))
                except PermissionError:
                    need_access.append((proposal, cover))
                except Exception as e:
                    _log("batch tags: save %s: %s: %s" % (os.path.basename(path), type(e).__name__, e))
                    errors.append((os.path.basename(path), str(e) or type(e).__name__))
                run_on_ui_thread(lambda i=index + 1, n=name: self.update_progress(
                    tr("Записываю теги: %d из %d") % (i, total), n, i, total))
            uris = []
            if need_access and not self.access_asked and not stop.is_set():
                uris = tags.media_uris([p["path"] for p, _ in need_access])
            stopped = stop.is_set()
            run_on_ui_thread(lambda: self.save_pass_done(saved, need_access, uris, errors, stopped))

        threading.Thread(target=worker, name="sculpt-batch-save", daemon=True).start()

    def save_pass_done(self, saved, need_access, uris, errors, stopped):
        if not self.alive:
            # the player was closed while writing: what is already in the files still has to reach the library
            data = self.owner.data
            for path, _, _ in saved:
                data.covers.forget(path)
            if saved:
                tags.rescan_many([path for path, _, _ in saved], data.scan)
            return
        self.stop_event = None
        if saved:
            self.apply_saved_to_library(saved)
            self.saved_so_far.extend(saved)
        self.errors_so_far.extend(errors)
        if need_access and not stopped and not self.access_asked and uris:
            if tags.request_access_uris(uris, self.access_answer, self.owner.plugin):
                self.access_asked = True
                self.pending_access = need_access
                self.say(tr("Android спрашивает разрешение на изменение файлов. Разреши, и запись продолжится."))
                return
        for proposal, _ in need_access:
            self.errors_so_far.append((os.path.basename(proposal["path"]), tr("нет доступа")))
        self.finish_save(stopped)

    def access_answer(self, code, data):
        if not self.alive:
            return
        pending, self.pending_access = self.pending_access, []
        if code == -1 and pending:
            self.start_save(pending, first_pass=False)
            return
        for proposal, _ in pending:
            self.errors_so_far.append((os.path.basename(proposal["path"]), tr("доступ не дан")))
        self.finish_save(False)

    def apply_saved_to_library(self, saved):
        """Updates in-memory track info, cover cache, playing song, and schedules a MediaStore rescan."""
        owner = self.owner
        paths = []
        for path, changes, _ in saved:
            paths.append(path)
            owner.data.covers.forget(path)
            track = owner.data.by_path.get(path)
            if track is not None:
                for key in ("title", "artist", "album"):
                    if key in changes:
                        track[key] = changes[key] or {"title": track["title"], "artist": UNKNOWN_ARTIST, "album": ""}[key]
            if hasattr(owner.plugin, "song_rewritten"):
                owner.plugin.song_rewritten(path)
        owner.data.grouped = None
        owner.data.covers.warm(paths, first=True)
        owner.data_changed()
        library = getattr(owner.player, "library", None)
        if library is not None and library is not owner:
            library.data_changed()
        tags.rescan_many(paths, owner.data.scan)

    def finish_save(self, stopped):
        saved_count = len(self.saved_so_far)
        error_count = len(self.errors_so_far)
        self.access_asked = False
        self.pending_access = []
        self.saved_so_far = []
        self.errors_so_far = []
        self.proposals = []
        self.mode = "list"
        if saved_count and not error_count:
            text = tr("Теги записаны: %s") % songs_label(saved_count)
            self.say(text, "saved_messages")
        elif saved_count and error_count:
            self.say(tr("Записано: %d, не удалось: %d") % (saved_count, error_count))
        elif stopped:
            self.say(tr("Запись остановлена."))
        else:
            self.say(tr("Теги не записаны."))
        self.refresh()

    def dispose(self):
        if self.stop_event is not None:
            self.stop_event.set()
        tags.drop_pending()
        self.pending_access = []
        super().dispose()
