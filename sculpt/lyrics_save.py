# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Saving the lyrics the module LyricFy shows into the song itself: plain text, LRC (a time at each line) or, as an
experiment, Enhanced LRC (a time at each word); into the file's tags or a .lrc file of the same name beside it.
The line under the lyrics saves the text on the screen at once (save_shown), in the form and place chosen last; held, it
asks for them (choose_shown). The module's own text ("lyrics_export") is for open_save, which has no text on screen."""

import os
import re
import time
import zlib

from android_utils import run_on_ui_thread
from java import jclass

from .i18n import tr
from .common import _dp, _log

KINDS = (("plain", tr("Обычный текст"), tr("Только строки, без времени.")),
         ("lrc", tr("По строкам (LRC)"), tr("У каждой строки своё время.")),
         ("words", tr("По словам — эксперимент"), tr("Enhanced LRC: время у каждого слова. Читают его не все плееры.")))
PLACES = (("tags", tr("В теги файла"), tr("Текст едет вместе с песней. Потом плеер берёт его из тегов, а не ищет.")),
          ("file", tr("Файл .lrc рядом с песней"), tr("Отдельный файл с тем же именем. Сама песня не меняется.")))
KIND_KEY = "lyrics_save_kind"
PLACE_KEY = "lyrics_save_place"
MENU_GONE_MS = 380  # the song menu fades out first: the sheet's blurred backdrop must not catch it


_SOURCE = re.compile(r"\[re:Succubus Player; (.+); ([0-9a-f]{8})\]")


def _checksum(rows):
    """Of the words and times alone: a container's own line ends and blank lines do not count."""
    return "%08x" % zlib.crc32("\n".join(row for row in rows if row).encode("utf-8"))


def with_source(text, service):
    """A service's text with a line on top saying so: this player, the service, a checksum of the rest (P-187). LRC's
    own form for "made with": the client, LyricFy and other LRC readers pass over it, in a plain text too."""
    if not text or not service:
        return text
    rows = [row.strip() for row in text.splitlines()]
    return "[re:Succubus Player; %s; %s]\n%s" % (re.sub(r"[\[\]\r\n]", "", service), _checksum(rows), text)


def source_of(text):
    """(service, 2 times by words / 1 by lines / 0 none) of a text saved from a service and not touched since: a better
    one may stand in for it. None for the listener's own, for one edited anywhere, and for one without the line."""
    rows = [row.strip() for row in (text or "").splitlines()]
    while rows and not rows[0]:
        rows.pop(0)
    found = _SOURCE.fullmatch(rows[0]) if rows else None
    if found is None or found.group(2) != _checksum(rows[1:]):
        return None
    body = "\n".join(rows[1:])
    return found.group(1), 2 if re.search(r"<\d+:\d", body) else 1 if re.search(r"^\[\d+:\d", body, re.M) else 0


def exporter(plugin):
    """LyricFy's export, None without the module (or with one older than this)."""
    modules = getattr(plugin, "modules", None)
    return modules.get("lyrics_export") if modules is not None else None


def _stamp(ms):
    hundredths = max(0, int(ms)) // 10
    return "%02d:%02d.%02d" % (hundredths // 6000, hundredths // 100 % 60, hundredths % 100)


def _marked(text, words):
    """A line in Enhanced LRC, words as [start, end, from, to]: <mm:ss.xx> before each word, and one after the last
    word for its end."""
    out, at = [], 0
    for start, _, begin, end in words:
        out.append("%s<%s>%s" % (text[at:begin], _stamp(start), text[begin:end]))
        at = end
    out.append(text[at:])
    if words[-1][1] > 0:
        out.append("<%s>" % _stamp(words[-1][1]))
    return "".join(out)


def shown_text(lyrics, extras=None):
    """The client's Lyrics on the screen as texts to keep: {"plain", "lrc", "words", "source"}, None for a form it has
    no times for; LyricFy adds "service", the source when it is an online one (with_source). Backing vocals go into brackets at their line's end, as texts write them (LyricFy reads them back).
    extras: what 13.1's lines do not hold, a line each: [voice, [[start, end, from, to]], backing, its words] or None."""
    if lyrics is None:
        return None
    field = lambda owner, name: owner.getClass().getField(name)  # noqa: E731  (a static synced() hides the field)

    def words_of(line):
        try:
            words = field(line, "words").get(line)
        except Exception:
            return []  # 13.1
        return [[int(field(word, name).get(word)) for name in ("start", "end", "from", "to")] for word in words or ()]

    def backing_of(line):
        try:
            back = field(line, "background").get(line)
        except Exception:
            return "", []
        return ("", []) if back is None else (str(back.text or ""), words_of(back))

    synced = bool(field(lyrics, "synced").getBoolean(lyrics))
    lines = field(lyrics, "lines").get(lyrics)
    plain, lrc, marked, any_words = [], [], [], False
    for i in range(lines.size()):
        line = lines.get(i)
        text = str(line.text or "")
        extra = extras[i] if extras and i < len(extras) else None
        if extra:
            words, backing, backing_words = extra[1], extra[2] or "", extra[3]
        else:
            words, (backing, backing_words) = words_of(line), backing_of(line)
        left, right = ("", "") if not backing or backing.startswith("(") else ("(", ")")
        tail = " %s%s%s" % (left, backing, right) if backing.strip() else ""
        plain.append((text + tail).strip())
        if not synced:
            continue
        start = "[%s]" % _stamp(int(line.time))
        lrc.append(start + text + tail)
        any_words = any_words or bool(words)
        if tail and backing_words:
            tail = " %s%s%s" % (left, _marked(backing, backing_words), right)
        marked.append(start + (_marked(text, words) if words else text) + tail)
    body = "\n".join(plain).strip()
    if not body:
        return None
    return {"plain": body, "lrc": "\n".join(lrc) + "\n" if lrc else None,
            "words": "\n".join(marked) + "\n" if any_words else None, "source": ""}


def save_shown(player, path, result, query, saved=None):
    """One tap: this very text (shown_text) goes into the song, with no search and no questions."""
    sheet = SaveSheet(player, path, result, query)
    sheet.after = saved
    sheet.save()


def choose_shown(player, path, result, query, saved=None):
    """The same text, asking for the form and the place first."""
    sheet = SaveSheet(player, path, result, query)
    sheet.after = saved
    sheet.show()


def open_save(player, message, path):
    """Asks LyricFy for the playing song's lyrics (off the UI thread), then the sheet."""
    plugin = player.plugin
    export = exporter(plugin)

    def say(text, animation="info"):
        plugin.bulletin(player.sheet, animation, text)

    if export is None or not path:
        say(tr("Сохранять текст в песню умеет модуль LyricFy, и только для песни с телефона."))
        return
    query = jclass("com.exteragram.messenger.player.TrackQuery").forMessage(message)
    if query is None:
        say(tr("Не понял, что это за песня."))
        return
    title, artist, seconds = str(query.title() or ""), str(query.artist() or ""), int(query.duration())

    started = time.monotonic()
    answered = []

    def task():
        return export(title, artist, seconds)

    def done(result):
        answered.append(True)
        if not result or not (result.get("plain") or result.get("lrc")):
            say(tr("LyricFy не нашёл текст этой песни."))
            return
        left = MENU_GONE_MS - int((time.monotonic() - started) * 1000)
        show = lambda: SaveSheet(player, path, result, (title, artist)).show()  # noqa: E731
        if left > 0:
            run_on_ui_thread(show, left)
        else:
            show()

    from .tag_ui import background

    def failed(text):
        answered.append(True)
        say(tr("Не вышло: %s") % text)

    background(task, done, failed)
    run_on_ui_thread(lambda: answered or say(tr("Готовлю текст…")), 600)  # only when LyricFy has to search


class SaveSheet:
    def __init__(self, player, path, result, query):
        self.player = player
        self.plugin = player.plugin
        self.path = path
        self.result = result
        self.query = query
        self.kinds = [k for k in KINDS if result.get(k[0])]
        self.kind = self.pick_saved(KIND_KEY, [k[0] for k in self.kinds], "lrc" if result.get("lrc") else "plain")
        self.place = self.pick_saved(PLACE_KEY, [p[0] for p in PLACES], "tags")
        self.rows = {}
        self.access_asked = False
        self.after = None  # called once the text is written

    def pick_saved(self, key, allowed, default):
        saved = str(self.plugin.get_setting(key, default) or default)
        return saved if saved in allowed else (default if default in allowed else allowed[0])

    def say(self, text, animation="info"):
        self.plugin.bulletin(self.player.sheet, animation, text)

    def show(self):
        from .sheets import Sheet
        sheet = Sheet(self.player.context, self.player)
        self.sheet = sheet
        sheet.icon(("msg_photo_text2", "msg_message", "msg_edit"))
        sheet.title(tr("Сохранить текст в песню"))
        source = self.result.get("source") or ""
        sheet.text(tr("Текст от LyricFy · %s") % source if source else tr("Текст от LyricFy"))
        sheet.view(self.group(tr("Какой текст"), self.kinds, "kind"), top=18)
        sheet.view(self.group(tr("Куда"), PLACES, "place"), top=14)
        sheet.button(tr("Сохранить"), self.save)
        sheet.button(tr("Закрыть"), None, kind="tonal")
        sheet.show()

    def group(self, caption, options, field):
        sheet = self.sheet
        colors = sheet.colors
        context = self.player.context
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        column = LinearLayout(context)
        column.setOrientation(1)
        head = sheet.label(13, colors.gray, bold=True)
        head.setText(caption)
        head.setPadding(_dp(6), 0, 0, _dp(6))
        column.addView(head)
        for value, name, hint in options:
            row = LinearLayout(context)
            row.setOrientation(0)
            row.setGravity(16)
            row.setPadding(_dp(16), _dp(11), _dp(14), _dp(11))
            texts = LinearLayout(context)
            texts.setOrientation(1)
            label = sheet.label(15, colors.text)
            label.setText(name)
            texts.addView(label)
            note = sheet.label(12, colors.gray)
            note.setText(hint)
            note.setPadding(0, _dp(2), 0, 0)
            texts.addView(note)
            row.addView(texts, Params(0, -2, 1.0))
            mark = jclass("android.widget.ImageView")(context)
            row.addView(mark, Params(_dp(24), _dp(24)))
            sheet.click(row, lambda v=value, f=field: self.choose(f, v))
            at = Params(-1, -2)
            at.topMargin = _dp(6) if column.getChildCount() > 1 else 0
            column.addView(row, at)
            self.rows[(field, value)] = (row, label, mark)
        self.paint(field)
        return column

    def choose(self, field, value):
        setattr(self, field, value)
        self.plugin.set_setting(KIND_KEY if field == "kind" else PLACE_KEY, value)
        self.paint(field)

    def paint(self, field):
        from .sheets import drawable, pressable, with_alpha
        colors = self.sheet.colors
        chosen = getattr(self, field)
        for (f, value), (row, label, mark) in self.rows.items():
            if f != field:
                continue
            mine = value == chosen
            if self.sheet.m3e:
                fg = colors.on_primary_container if mine else colors.text
                label.setTextColor(fg)
                check = drawable(self.player.context, ("msg_check_s", "msg_check", "checkbig")) if mine else None
                if check is not None:
                    check.setTint(fg)
                mark.setImageDrawable(check)
                pressable(row, colors.primary_container if mine else colors.plate, _dp(20),
                          with_alpha(fg, 40))
            else:
                label.setTextColor(colors.accent if mine else colors.text)
                check = drawable(self.player.context, ("msg_check_s", "msg_check", "checkbig")) if mine else None
                if check is not None:
                    check.setTint(colors.accent)
                mark.setImageDrawable(check)
                pressable(row, with_alpha(colors.accent, 26) if mine else colors.plate, _dp(16), with_alpha(colors.text, 40),
                          outline=with_alpha(colors.accent, 140) if mine else 0)

    # -- writing

    def text(self):
        return with_source(self.result.get(self.kind) or self.result.get("plain") or "", self.result.get("service"))

    def save(self):
        if self.place == "tags":
            self.save_tags()
        else:
            self.save_file()

    def save_tags(self):
        from . import tags
        from .tag_ui import background
        path, text = self.path, self.text()

        def task():
            try:
                tags.save(path, {"lyrics": text})
            except PermissionError:
                return "permission"
            return "saved"

        def done(result):
            if result == "permission":
                if self.access_asked:
                    self.access_asked = False
                    self.say(tr("Android не дал изменить этот файл."))
                elif tags.request_access(path, self.access_answer, self.plugin):
                    self.access_asked = True
                    self.say(tr("Android спрашивает, можно ли изменить этот файл. Разреши, и текст запишется сам."))
                else:
                    self.say(tr("Android не дал изменить этот файл."))
                return
            self.access_asked = False
            tags.rescan(path)
            self.saved(tr("Текст записан в теги песни."))

        background(task, done, lambda error: self.say(tr("Текст не записан. %s") % error))

    def access_answer(self, code, data):
        if code == -1:
            self.save_tags()
        else:
            self.access_asked = False
            self.say(tr("Доступ не дан, текст не записан."))

    def save_file(self, replace=False):
        target = os.path.splitext(self.path)[0] + ".lrc"
        if os.path.exists(target) and not replace:
            from .sheets import confirm
            confirm(self.player.context, tr("Заменить файл .lrc?"),
                    tr("Рядом с песней уже лежит «%s». Старый текст пропадёт.") % os.path.basename(target),
                    tr("Заменить"), lambda: self.save_file(True), owner=self.player, icons=("msg_photo_text2", "msg_edit"),
                    danger=True)
            return
        from .tag_ui import background
        text = self.text()

        def task():
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            _log("lyrics: wrote %s, %d chars" % (os.path.basename(target), len(text)))
            return target

        def failed(error):
            _log("lyrics: .lrc beside %s: %s" % (os.path.basename(self.path), error))
            self.say(tr("Android не дал создать файл рядом с песней. Сохрани текст в теги."))

        background(task, lambda _: self.saved(tr("Текст сохранён в «%s».") % os.path.basename(target)), failed)

    def saved(self, text):
        self.say(text, "saved_messages")
        if self.after is not None:
            self.after()
        upgrade = getattr(self.plugin, "lyrics_upgrade", None)
        if upgrade is not None:
            try:
                upgrade.refresh(*self.query)  # the playing song's lyrics are loaded again: the saved ones now
            except Exception as e:
                _log("lyrics refresh: %s" % e)
