# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Metadata search goes through Mornye extensions (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""The tag editor with hints from the services, and the list of songs whose tags need a look."""

import os
import re
import threading
import time

from android_utils import run_on_ui_thread
from java import jarray, jbyte, jclass

from .i18n import tr
from . import tags
from .common import UNKNOWN_ARTIST, _dp, _log
from .rows import EditorAction, RemoteRows, seconds_of
from .library_ui import TextChanged

SEARCH_PROVIDERS = 2  # metadata providers asked, in priority order, until this many answered
CANDIDATES = 8
SLOW_SECONDS = 10  # an extension that failed after this long is left out of the rest of a batch
PILL_KEYS = ("title", "artist", "album", "albumartist", "date", "genre", "tracknumber", "discnumber", "isrc", "cover")
PILL_NAMES = {"title": tr("Название"), "artist": tr("Исполнитель"), "album": tr("Альбом"), "albumartist": tr("Исполнитель альбома"),
              "date": tr("Год"), "genre": tr("Жанр"), "tracknumber": tr("Дорожка"), "discnumber": tr("Диск"), "isrc": "ISRC", "cover": tr("Обложка")}


def lrclib(title, artist, duration):
    """LRCLIB's lyrics for the song, None when it has none. Off the UI thread."""
    import requests
    headers = {"User-Agent": "SuccubusPlayer (exteraGram plugin)"}
    params = {"track_name": title, "artist_name": artist}
    if duration:
        params["duration"] = int(duration)
    try:
        answer = requests.get("https://lrclib.net/api/get", params=params, headers=headers, timeout=12)
        data = answer.json() if answer.status_code == 200 else None
        if not data:
            answer = requests.get("https://lrclib.net/api/search", params={"q": "%s %s" % (artist, title)}, headers=headers, timeout=12)
            items = answer.json() if answer.status_code == 200 else []
            data = items[0] if items else None
    except Exception as e:
        _log("lrclib: %s" % e)
        return None
    text = (data.get("syncedLyrics") or data.get("plainLyrics") or "") if isinstance(data, dict) else ""
    return text or None


def background(task, done, failed):
    """task() on its own thread (saving a tag needs no extension manager); done(result) or failed(text) on the UI thread."""
    def run():
        try:
            result = task()
        except Exception as e:
            _log("tags: task failed: %s: %s" % (type(e).__name__, e))
            text = str(e) or type(e).__name__
            run_on_ui_thread(lambda: failed(text))
            return
        run_on_ui_thread(lambda: done(result))

    threading.Thread(target=run, name="sculpt-tags", daemon=True).start()


UNKNOWN_VALUES = frozenset({"unknown", "<unknown>", "unknown artist", "unknown title", "unknown album", "untitled"})


def broken(text):
    """Letters a wrong encoding turned into question marks: "??" in a row, or more question marks than a title has."""
    text = text or ""
    return "??" in text or text.count("?") >= 3


def is_unknown(text):
    """Placeholder words players and rippers write when a tag is missing."""
    return (text or "").strip().casefold() in UNKNOWN_VALUES


def is_file_name(title, artist, path):
    """Whether a title is only the file's name. A file named just like its song is fine, so with a real author the
    title has to look like a file name: underscores, an extension, or the author in it."""
    name = os.path.basename(path or "")
    stem = os.path.splitext(name)[0]
    title, artist = (title or "").strip(), (artist or "").strip()
    if not stem or title not in (stem, name):
        return False
    if not artist or artist == UNKNOWN_ARTIST or is_unknown(artist):
        return True
    return title == name or "_" in title or (" - " in title and artist.casefold() in title.casefold())


def cover_missing(covers, path, check_disk=False):
    """True when covers already knows the file has no picture. check_disk=False stays in memory (UI-thread safe)."""
    if covers is None or not path:
        return False
    if check_disk:
        known, jpg = covers.cached(path)
        return bool(known) and jpg is None
    return path in covers.known and covers.known[path] is None


def tag_issues(track, covers=None, check_disk=False):
    """Short labels of what is empty or broken in track's tags; empty list when nothing needs a look."""
    issues = []
    path = track.get("path") or ""
    title = (track.get("title") or "").strip()
    artist = (track.get("artist") or "").strip()
    album = (track.get("album") or "").strip()
    if not title:
        issues.append(tr("нет названия"))
    elif is_unknown(title):
        issues.append(tr("«%s» в названии") % title)
    elif is_file_name(title, artist, path):
        issues.append(tr("имя файла вместо названия"))
    if not artist or artist == UNKNOWN_ARTIST:
        issues.append(tr("нет исполнителя"))
    elif is_unknown(artist):
        issues.append(tr("«%s» в исполнителе") % artist)
    if not album:
        issues.append(tr("нет альбома"))
    elif is_unknown(album):
        issues.append(tr("«%s» в альбоме") % album)
    if broken(title) or broken(artist) or broken(album):
        issues.append(tr("битая кодировка"))
    if cover_missing(covers, path, check_disk=check_disk):
        issues.append(tr("нет обложки"))
    return issues


def needs_look(track, covers=None, check_disk=False):
    """A song whose tags are likely wrong or missing: no album, no real author, a "?" left by a broken encoding."""
    return bool(tag_issues(track, covers, check_disk=check_disk))


def search_query(track, before=None, path=None):
    """Default metadata search query for a song, skipping placeholder and broken values."""
    track = track or {}
    before = before or {}
    path = path or track.get("path") or ""
    stem = os.path.splitext(os.path.basename(path))[0] if path else ""
    artist = (before.get("artist") or track.get("artist") or "").strip()
    if artist == UNKNOWN_ARTIST or is_unknown(artist) or broken(artist):
        artist = ""
    title = (before.get("title") or track.get("title") or "").strip()
    if not title or is_unknown(title) or broken(title):
        title = stem
    return ("%s %s" % (artist, title)).strip() or stem


def search_metadata(manager, query, duration=0, providers=SEARCH_PROVIDERS, limit=CANDIDATES, stop=None, tries=0, slow=None):
    """Asks metadata extensions in priority order for tracks matching query, sorted by duration closeness.
    For many songs in a row: tries caps how many answer or hang for one song (one that refuses at once, waiting for a
    login, does not count), slow is a set kept between the calls with the extensions that hung. Call off the UI thread."""
    found, asked, tried = [], 0, 0
    names = [ext for ext in manager.priorities("metadata") if not slow or ext not in slow]
    for ext in names:
        if tries and tried >= tries:
            break
        if stop is not None and stop.is_set():
            break
        started = time.time()
        try:
            value = manager.provider_call(ext, "searchTracks", [query, 6], 30000)
        except Exception as e:
            spent = time.time() - started
            _log("tags: search in %s failed after %.1f s: %s" % (ext, spent, e))
            if spent > SLOW_SECONDS:
                tried += 1
                if slow is not None:
                    slow.add(ext)
            continue
        tried += 1
        items = [i for i in ((value or {}).get("tracks") or []) if isinstance(i, dict)]
        manifest = manager.manifest(ext)
        service = manifest.display_name if manifest is not None else ext
        for item in items:
            item["service_name"] = service
        found += items
        asked += 1 if items else 0
        if asked >= providers:
            break
    if duration:
        # the same recording runs the same length: within ten seconds goes first
        found.sort(key=lambda i: abs(int(i.get("duration_ms") or 0) // 1000 - int(duration)) > 10)
    return found[:limit]


class TagScreen(RemoteRows):
    """A song's tags: as they are ("было") and as they will be. "Search the internet" at the top, folded, finds the
    song in the services; the tag pills choose which tags a found version fills."""

    def __init__(self, owner, path):
        super().__init__(owner, tr("Теги"))
        self.path = path
        self.track = owner.data.by_path.get(path, {})
        self.before = tags.read(path)
        self.fields = {}
        self.cover_url = None
        self.cover_bytes = None
        self.access_asked = False
        self.saving = False
        self.query_field = None
        self.query_action = None
        self.open = False
        self.searched = False
        self.chosen = {key for key in PILL_KEYS if self.is_empty(key)}
        self.page()
        self.set_subtitle(os.path.basename(path))
        self.build_search()
        self.start_body()
        self.build_fields()

    def is_empty(self, key):
        """Empty for "choose the empty ones": nothing or a zero (what an M4A stores for no number); the cover when
        the file has none."""
        if key == "cover":
            known, jpg = self.owner.data.covers.cached(self.path)
            return bool(known) and jpg is None
        return str(self.before.get(key) or "").strip() in ("", "0", "0/0")

    # -- "search the internet"

    def build_search(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), _dp(12), _dp(16), _dp(12))
        head.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(20)))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, "accent")
        head.addView(icon, owner.params(22, 22))
        title = self.label(16, "text", True)
        title.setText(tr("Поиск в интернете"))
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(12))
        head.addView(title, at)
        self.fold_arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(self.fold_arrow, ("arrow_more", "msg_arrow_more"))
        self.tint_icon(self.fold_arrow, "textSecondary")
        head.addView(self.fold_arrow, owner.params(20, 20))
        head.setContentDescription(tr("Поиск в интернете, развернуть"))
        self.click(head, self.toggle_search)
        place = Params(-1, -2)
        place.setMargins(_dp(12), _dp(4), _dp(12), _dp(4))
        self.content.addView(head, place)
        self.search_box = jclass("android.widget.LinearLayout")(owner.context)
        self.search_box.setOrientation(1)
        self.search_box.setVisibility(8)
        self.content.addView(self.search_box, Params(-1, -2))
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(16), 0, _dp(4), 0)
        pill.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(24)))
        self.query_field = jclass("android.widget.EditText")(owner.context)
        self.query_field.setText(search_query(self.track, self.before, self.path))
        self.query_field.setTextSize(2, 15.0)
        self.query_field.setSingleLine(True)
        self.query_field.setBackground(None)
        self.query_field.setImeOptions(3)
        self.query_field.setTextColor(owner.color("text"))
        self.query_field.setHintTextColor(owner.color("textSecondary"))
        self.query_field.setHint(tr("Исполнитель и название"))
        self.query_action = EditorAction(lambda: self.guarded(self.search))
        self.query_field.setOnEditorActionListener(self.query_action)
        pill.addView(self.query_field, Params(0, -1, 1.0))
        pill.addView(self.icon_button(("outline_search_1_24", "msg_search"), tr("Искать"), self.search), owner.params(40, 40))
        place = Params(-1, _dp(48))
        place.setMargins(_dp(16), _dp(8), _dp(16), _dp(4))
        self.search_box.addView(pill, place)
        label = self.label(13, "textSecondary")
        label.setText(tr("Что взять из найденного:"))
        place = Params(-1, -2)
        place.setMargins(_dp(20), _dp(10), _dp(20), _dp(6))
        self.search_box.addView(label, place)
        self.pills = jclass("android.widget.LinearLayout")(owner.context)
        self.pills.setOrientation(1)
        self.pills.setPadding(_dp(16), 0, _dp(16), 0)
        self.search_box.addView(self.pills, Params(-1, -2))
        quick = jclass("android.widget.LinearLayout")(owner.context)
        quick.setOrientation(0)
        quick.setPadding(_dp(16), _dp(4), _dp(16), _dp(4))
        for text, action in ((tr("Выбрать всё"), self.choose_all), (tr("Убрать всё"), self.choose_none), (tr("Выбрать пустые"), self.choose_empty)):
            at = Params(-2, -2)
            at.setMarginEnd(_dp(8))
            quick.addView(self.pill(text, False, action), at)
        scroller = jclass("android.widget.HorizontalScrollView")(owner.context)
        scroller.setHorizontalScrollBarEnabled(False)
        scroller.addView(quick)
        self.search_box.addView(scroller, Params(-1, -2))
        self.hints = jclass("android.widget.LinearLayout")(owner.context)
        self.hints.setOrientation(1)
        self.search_box.addView(self.hints, Params(-1, -2))
        self.draw_pills()

    def toggle_search(self):
        self.open = not self.open
        self.search_box.setVisibility(0 if self.open else 8)
        self.fold_arrow.setRotation(180.0 if self.open else 0.0)
        if self.open and not self.searched:
            self.search()

    def on_width_changed(self):
        self.draw_pills()

    def draw_pills(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.pills.removeAllViews()
        width = owner.screen_width() - _dp(32)
        spec = jclass("android.view.View$MeasureSpec").makeMeasureSpec(0, 0)
        line, used = None, 0
        for key in PILL_KEYS:
            chosen = key in self.chosen
            chip = self.pill(PILL_NAMES[key], chosen, lambda k=key: self.flip(k), chip=True)
            chip.setContentDescription("%s, %s" % (PILL_NAMES[key], tr("брать") if chosen else tr("не брать")))
            chip.measure(spec, spec)
            need = int(chip.getMeasuredWidth()) + _dp(8)
            if line is None or used + need > width:
                line = jclass("android.widget.LinearLayout")(owner.context)
                line.setOrientation(0)
                place = Params(-1, -2)
                place.bottomMargin = _dp(8)
                self.pills.addView(line, place)
                used = 0
            at = Params(-2, -2)
            at.setMarginEnd(_dp(8))
            line.addView(chip, at)
            used += need

    def flip(self, key):
        self.chosen ^= {key}
        self.draw_pills()

    def choose_all(self):
        self.chosen = set(PILL_KEYS)
        self.draw_pills()

    def choose_none(self):
        self.chosen = set()
        self.draw_pills()

    def choose_empty(self):
        self.chosen = {key for key in PILL_KEYS if self.is_empty(key)}
        self.draw_pills()

    def search(self):
        query = str(self.query_field.getText()).strip()
        if not query:
            return
        self.searched = True
        try:
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.query_field)
        except Exception:
            pass
        self.hints.removeAllViews()
        if getattr(self.owner.plugin, "extensions", None) is None:  # the services are the module mornye_search's
            self.note(self.hints, tr("Подсказки из сервисов — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return
        self.note(self.hints, tr("Ищу «%s» в сервисах…") % query)
        length = int(self.track.get("duration") or 0)

        self.run(lambda manager: search_metadata(manager, query, length), self.show_hints,
                 lambda text: (self.hints.removeAllViews(), self.note(self.hints, tr("Не получилось найти. %s") % text)))

    def show_hints(self, items):
        self.hints.removeAllViews()
        if not items:
            self.note(self.hints, tr("Сервисы ничего не нашли. Измени запрос или впиши теги сам."))
            return
        plate = self.card(self.hints, tr("Найдено"))
        for item in items:
            details = " · ".join(p for p in (item.get("artists"), item.get("album_name"), str(item.get("release_date") or "")[:4],
                                             seconds_of(item), item.get("service_name")) if p)
            self.item_row(plate, item.get("name") or "", details, lambda i=item: self.fill(i), image=self.remote_image(item))

    def fill(self, item):
        if not self.chosen:
            self.say(tr("Отметь, что взять: пиллы над результатами."))
            return
        taken = 0
        for key, value in tags.from_item(item).items():
            if value and key in self.chosen and key in self.fields:
                self.fields[key].setText(value)
                taken += 1
        if "cover" in self.chosen and item.get("cover_url"):
            self.cover_url = str(item["cover_url"])
            self.cover_bytes = None
            self.paint_cover()
            taken += 1
        self.say(tr("Взято из «%s»: %d. Проверь и нажми «Сохранить».") % (item.get("service_name") or tr("сервиса"), taken))

    # -- the fields

    def add_field(self, container, key, label):
        """A tag's name, what it was, and the field that holds what it becomes."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        title = self.label(14, "text", True)
        title.setText(label)
        place = Params(-1, -2)
        place.setMargins(_dp(20), _dp(12), _dp(20), 0)
        container.addView(title, place)
        was = self.label(12, "textSecondary")
        before = self.before.get(key) or ""
        was.setText(tr("было: %s") % ((before[:60] + "…") if len(before) > 60 else (before or tr("пусто"))))
        place = Params(-1, -2)
        place.setMargins(_dp(20), 0, _dp(20), 0)
        container.addView(was, place)
        field = jclass("android.widget.EditText")(owner.context)
        field.setText(before)
        field.setTextSize(2, 16.0)
        if key in tags.MULTILINE:
            field.setSingleLine(False)
            if key == "lyrics":
                field.setMinLines(4)
            else:
                field.setMaxLines(8)
        else:
            field.setSingleLine(True)
        field.setTextColor(owner.color("text"))
        field.setHintTextColor(owner.color("textSecondary"))
        field.setHint(label)
        field.setContentDescription(label)
        place = Params(-1, -2)
        place.setMargins(_dp(16), 0, _dp(16), 0)
        container.addView(field, place)
        self.fields[key] = field

    def toggle_lyrics(self):
        self.open_lyrics(self.lyrics_box.getVisibility() != 0)

    def open_lyrics(self, opened):
        self.lyrics_box.setVisibility(0 if opened else 8)
        self.lyrics_arrow.setRotation(180.0 if opened else 0.0)

    def find_lyrics(self):
        """The lyrics extensions first (the module mornye_search), then LRCLIB; the text lands in the field, and is
        written with "Save"."""
        title = str(self.fields["title"].getText()).strip()
        artist = str(self.fields["artist"].getText()).strip()
        album = str(self.fields["album"].getText()).strip()
        duration = int(self.track.get("duration") or 0)
        if not title:
            self.say(tr("Сначала укажи название песни."))
            return
        self.say(tr("Ищу текст…"))

        extensions = self.owner.plugin.extensions

        def task(_):
            found = extensions.find_lyrics(title, artist, album, duration) if extensions is not None else None
            if found:
                return found
            text = lrclib(title, artist, duration)
            return (text, "LRCLIB") if text else None

        def done(found):
            if not found:
                self.say(tr("Текст не нашёлся. Проверь название и исполнителя."))
                return
            self.fields["lyrics"].setText(found[0])
            self.open_lyrics(True)
            self.say(tr("Текст из %s. Проверь и нажми «Сохранить».") % found[1])

        self.run(task, done)

    def toggle_advanced(self):
        shown = self.advanced_box.getVisibility() == 0
        self.advanced_box.setVisibility(8 if shown else 0)
        self.advanced_arrow.setRotation(0.0 if shown else 180.0)
        self.advanced_row.setContentDescription(tr("Расширенные теги, %s") % (tr("развернуть") if shown else tr("свернуть")))

    def build_fields(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.section(self.body, tr("Теги"))
        for key, label in tags.MAIN_FIELDS:
            self.add_field(self.body, key, label)
        self.section(self.body, tr("Обложка"))
        self.cover_row = jclass("android.widget.LinearLayout")(owner.context)
        self.cover_row.setOrientation(0)
        self.cover_row.setGravity(16)
        self.cover_row.setPadding(_dp(20), _dp(4), _dp(16), _dp(4))
        self.body.addView(self.cover_row, Params(-1, -2))
        self.paint_cover()
        choose = self.pill(tr("Выбрать обложку"), False, self.choose_cover)
        choose.setContentDescription(tr("Выбрать картинку обложки из памяти телефона"))
        place = Params(-2, -2)
        place.setMargins(_dp(20), _dp(8), _dp(20), 0)
        self.body.addView(choose, place)
        # the rest of the tags, folded: most songs need only the main ones
        self.advanced_box = jclass("android.widget.LinearLayout")(owner.context)
        self.advanced_box.setOrientation(1)
        self.advanced_box.setVisibility(8)
        filled = [label for key, label in tags.ADVANCED_FIELDS if self.before.get(key)]
        hint = (tr("заполнено: %d из %d") % (len(filled), len(tags.ADVANCED_FIELDS))) if filled else tr("Номера, ISRC, композитор, лейбл и другое")
        self.advanced_row, self.advanced_arrow = self.fold_header(self.body, ("menu_tag_edit", "msg_edit"),
                                                                  tr("Расширенные теги"), hint, self.toggle_advanced)
        for key, label in tags.ADVANCED_FIELDS:
            self.add_field(self.advanced_box, key, label)
        self.body.addView(self.advanced_box, Params(-1, -2))
        has_text = bool(self.before.get("lyrics"))
        self.lyrics_row, self.lyrics_arrow = self.fold_header(self.body, ("msg_photo_text2", "msg_edit"), tr("Текст песни"),
                                                              tr("Есть в файле") if has_text else tr("В файле нет текста"), self.toggle_lyrics)
        self.lyrics_box = jclass("android.widget.LinearLayout")(owner.context)
        self.lyrics_box.setOrientation(1)
        self.lyrics_box.setVisibility(8)
        finder = self.pill(tr("Найти текст в интернете"), False, self.find_lyrics)
        place = Params(-2, -2)
        place.setMargins(_dp(20), _dp(12), _dp(20), 0)
        self.lyrics_box.addView(finder, place)
        self.add_field(self.lyrics_box, "lyrics", tr("Текст песни"))
        self.body.addView(self.lyrics_box, Params(-1, -2))
        save = self.pill(tr("Сохранить"), True, self.save)
        save.setContentDescription(tr("Записать теги в файл"))
        place = Params(-1, _dp(48))
        place.setMargins(_dp(20), _dp(24), _dp(20), _dp(8))
        self.body.addView(save, place)
        self.save_button = save
        self.note(self.body, tr("Теги записываются прямо в файл, вернуть прежние будет нельзя."), size=12, top=0)

    def paint_cover(self):
        owner = self.owner
        self.cover_row.removeAllViews()
        old = owner.cover_view(8, 72)
        owner.bind_cover(old, self.path, 72)
        old.setContentDescription(tr("Выбрать обложку"))
        self.click(old, self.choose_cover)
        self.cover_row.addView(old, owner.params(72, 72))
        if not self.cover_url and not self.cover_bytes:
            return
        arrow = self.label(20, "textSecondary")
        arrow.setText("→")
        arrow.setPadding(_dp(12), 0, _dp(12), 0)
        self.cover_row.addView(arrow)
        if self.cover_bytes:
            new = owner.cover_view(8, 72)
            data = self.cover_bytes
            bitmap = jclass("android.graphics.BitmapFactory").decodeByteArray(jarray(jbyte)(data), 0, len(data))
            if bitmap is not None:
                new.setImageBitmap(bitmap)
        else:
            new = self.remote_image({"cover_url": self.cover_url}, size=72)
        self.cover_row.addView(new, owner.params(72, 72))
        undo = self.icon_button(("msg_close", "ic_close_white"), tr("Оставить прежнюю обложку"), self.keep_cover)
        at = owner.params(40, 40)
        at.setMarginStart(_dp(12))
        self.cover_row.addView(undo, at)

    def keep_cover(self):
        self.cover_url = None
        self.cover_bytes = None
        self.paint_cover()

    def choose_cover(self):
        """The system picker; the picture it returns is shown as "will be" and is written with "Save"."""
        if not tags.pick_image(self.owner.plugin, self.picked):
            self.say(tr("Не получилось открыть выбор картинки."))

    def picked(self, code, data):
        if not self.alive:
            return
        uri = data.getData() if code == -1 and data is not None else None
        if uri is None:
            _log("tags: no picture chosen, result %s" % code)
            return
        self.say(tr("Читаю картинку…"))

        def failed(text):
            if self.alive:
                self.say(tr("Не получилось прочитать картинку. %s") % text)

        background(lambda: tags.read_image(uri), self.cover_read, failed)

    def cover_read(self, data):
        if not self.alive:
            return
        if not data:
            self.say(tr("Этот файл не картинка или её не удалось прочитать."))
            return
        self.cover_bytes = bytes(data)
        self.cover_url = None
        self.paint_cover()
        self.say(tr("Обложка выбрана. Нажми «Сохранить»."))

    # -- saving

    def values(self):
        return {key: str(field.getText()).strip() for key, field in self.fields.items()}

    def save(self):
        if self.saving:
            return
        values = self.values()
        changed = {key: value for key, value in values.items() if value != (self.before.get(key) or "")}
        cover_url, cover_bytes = self.cover_url, self.cover_bytes
        if not changed and not cover_url and not cover_bytes:
            self.say(tr("Ничего не изменилось."))
            return
        self.saving = True
        self.save_button.setText(tr("Сохраняю…"))
        path = self.path
        _log("tags: save %s, fields %s, cover %s" % (os.path.basename(path), sorted(changed), "picked" if cover_bytes else bool(cover_url)))

        def task():
            cover = cover_bytes
            if cover is None and cover_url:
                cover = tags.fetch_cover(cover_url)
                if cover is None:
                    raise ValueError(tr("Не получилось скачать обложку. Выбери другую или сохрани без неё."))
            try:
                tags.save(path, changed, cover)
            except PermissionError:
                return "permission"
            return "saved"

        def done(result):
            self.saving = False
            if self.alive:
                self.save_button.setText(tr("Сохранить"))
            if result == "permission":
                if self.access_asked:
                    self.access_asked = False
                    self.say(tr("Android не дал изменить этот файл."))
                elif tags.request_access(path, self.access_answer, self.owner.plugin):
                    self.access_asked = True
                    self.say(tr("Android спрашивает, можно ли изменить этот файл. Разреши, и теги запишутся сами."))
                else:
                    self.say(tr("Android не дал изменить этот файл."))
                return
            self.access_asked = False
            self.saved(path, values, changed)

        def failed(text):
            self.saving = False
            if self.alive:
                self.save_button.setText(tr("Сохранить"))
            self.say(tr("Теги не записаны. %s") % text)

        background(task, done, failed)

    def access_answer(self, code, data):
        if not self.alive:
            return
        if code == -1:
            self.save()
        else:
            self.access_asked = False
            self.say(tr("Доступ не дан, теги не записаны."))

    def saved(self, path, values, changed):
        """The file is written: the lists and the cover cache learn of it, the media scanner is told."""
        owner = self.owner
        self.before = values
        owner.data.covers.forget(path)
        track = owner.data.by_path.get(path)
        if track is not None:
            for key in ("title", "artist", "album"):
                if key in changed:
                    track[key] = changed[key] or {"title": track["title"], "artist": UNKNOWN_ARTIST, "album": ""}[key]
            owner.data.grouped = None
            owner.data_changed()
        self.say(tr("Теги записаны"), "saved_messages")
        owner.data.covers.warm([path], first=True)
        if hasattr(owner.plugin, "song_rewritten"):
            owner.plugin.song_rewritten(path)
        tags.rescan(path, owner.data.scan)
        if self.alive:
            owner.back()

    def dispose(self):
        tags.drop_pending()
        if self.query_action is not None:
            self.query_action.action = None
            try:
                self.query_field.setOnEditorActionListener(None)
            except Exception:
                pass
        super().dispose()
