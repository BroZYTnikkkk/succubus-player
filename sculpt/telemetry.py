# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Reports of the dev builds, sent to the player's authors by themselves (BroNik and Twentis 2026-12-23, P-232).

Only in a dev build (the version ends in .devN), only while the switch "telemetry" is on, and only after the listener has
been told: the sheet that turns the Dev channel on has the switch, and who was on that channel before sees a sheet once.
Betas and releases never send anything.

A report holds the phone's model, the versions, the switches and modules (devmode.info_text), how smooth the open player
was and what held its frames (load_meter), the errors of the player's own code and how Telegram last died. It never holds
songs, searches, chats, the account, files' paths: the text of an error goes along only for the kinds that name code.
"""

import json
import os
import re
import threading
import time
import traceback
import urllib.request
import uuid

from android_utils import run_on_ui_thread
from java import jclass

from .common import VERSION, _ctx, _dp, _log

# where the reports go: LyricFy's server, its author Twentis agreed (2026-12-23); empty: nothing is offered or sent
SERVER = "http://107.175.89.165:8000/client_log"
SETTING = "telemetry"
TOLD = "telemetry_told"
ID = "telemetry_id"
EXITS_AT = "telemetry_exit_at"

MEASURE = 300  # seconds of one opening of the player that are measured
FRAMES = 300  # an opening with fewer frames says nothing
SEND_EVERY = 600  # seconds between two reports
FIRST_AFTER = 60  # seconds after the start: errors of the start and the last crash
WAITING = 80  # lines kept while they cannot be sent
LINE = 480  # characters: the server cuts a line at 500
LINES = 100  # the server refuses a report with more
HITCHES = 12  # the longest ones of an opening
ERRORS = 20  # different ones in one run of Telegram
# their text names code, never what the listener has: attributes, types, classes
CODE_ERRORS = ("AttributeError", "NameError", "UnboundLocalError", "TypeError", "ImportError", "ModuleNotFoundError",
               "NoSuchMethodException", "NoSuchMethodError", "NoSuchFieldException", "NoSuchFieldError",
               "ClassNotFoundException", "NoClassDefFoundError")
EXITS = {4: "crash", 5: "native crash", 6: "not responding"}  # ApplicationExitInfo.REASON_*


def dev_build():
    return re.search(r"\.dev\d+$", VERSION) is not None


def offered(plugin):
    """Whether the switch is shown: there is a server, and this is a dev build or the next one will be."""
    from . import updater
    return bool(SERVER) and (dev_build() or updater.channel(plugin) == updater.DEV)


def is_on(plugin):
    return bool(plugin.get_setting(SETTING, True))


def active(plugin):
    return bool(SERVER) and dev_build() and is_on(plugin) and bool(plugin.get_setting(TOLD, False))


def answer(plugin, on):
    """The listener has read what is sent and left the switch so."""
    plugin.set_setting(SETTING, bool(on))
    plugin.set_setting(TOLD, True)
    if not on:
        reporter(plugin).forget()


def pieces(text):
    """A text in lines the server takes whole, cut between two words."""
    found = []
    while len(text) > LINE:
        at = text.rfind(" ", LINE // 2, LINE)
        at = at if at > 0 else LINE
        found.append(text[:at])
        text = "... " + text[at:].lstrip()
    return found + [text]


def phone_id(plugin):
    """Tells one phone's reports from another's of the same model: random, made here, tied to nothing."""
    made = str(plugin.get_setting(ID, "") or "")
    if not made:
        made = uuid.uuid4().hex[:8]
        plugin.set_setting(ID, made)
    return made


def error_line(name, exc):
    kind = type(exc).__name__
    frames = traceback.extract_tb(exc.__traceback__)[-4:] if exc.__traceback__ else []
    where = " < ".join("%s:%d" % (os.path.basename(f.filename), f.lineno) for f in reversed(frames))
    text = " (%s)" % " ".join(str(exc).split())[:160] if kind in CODE_ERRORS else ""
    return "error in %s: %s%s at %s" % (name, kind, text, where or "?")


class Reporter:
    """One per plugin (reporter(plugin)): gathers lines and sends them from a thread of its own."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.lines = []  # (time, text) not sent yet
        self.errors = set()
        self.sent_at = None
        self.sending = False
        self.gone = False  # the plugin was unloaded: what was posted for later does nothing
        self.last = ""  # the last report, for the listener to look at
        self.began = None  # the opening being measured: what the meter had counted before it
        self.exits_at = None
        self.lock = threading.Lock()

    def forget(self):
        with self.lock:
            self.lines = []
        self.stop_measuring()

    def add(self, *texts):
        with self.lock:
            self.lines += [(time.time(), part) for text in texts for part in pieces(text)]
            del self.lines[:-WAITING]

    # -- what is gathered

    def error(self, name, exc):
        if not active(self.plugin) or len(self.errors) >= ERRORS:
            return
        line = error_line(name, exc)
        if line in self.errors:
            return
        self.errors.add(line)
        self.add(line)
        run_on_ui_thread(self.send, 20000)

    def look_at_exits(self):
        """How Telegram died since the last look (Android 11 and newer): the native crashes leave no trace elsewhere."""
        try:
            if int(jclass("android.os.Build$VERSION").SDK_INT) < 30:
                return
            seen = int(self.plugin.get_setting(EXITS_AT, 0) or 0)
            newest = seen
            found = _ctx().getSystemService("activity").getHistoricalProcessExitReasons(None, 0, 10)
            for i in range(found.size()):
                info = found.get(i)
                at, why = int(info.getTimestamp()), EXITS.get(int(info.getReason()))
                newest = max(newest, at)
                if at > seen and why is not None and seen:
                    self.add("Telegram died: %s, %s" % (why, time.strftime("%m-%d %H:%M:%S", time.localtime(at / 1000.0))))
            if newest != seen:
                self.exits_at = newest
                if not seen:
                    self.plugin.set_setting(EXITS_AT, newest)  # deaths before the first dev build are not its own
        except Exception as e:
            _log("telemetry: exits: %s" % type(e).__name__)

    def measure(self):
        """The player opened: the load meter runs with it for a while."""
        if not active(self.plugin) or self.plugin.player is None or self.began is not None:
            return
        from .load_meter import profiler
        meter = profiler(self.plugin)
        self.began = began = {"at": time.time(), "frames": meter.frames_seen, "late": meter.frames_late,
                              "hitches": meter.hitch_count, "readings": []}
        meter.listeners.append(self.reading)
        meter.update()
        run_on_ui_thread(lambda: self.began is began and self.measured(), MEASURE * 1000)

    def reading(self, reading):
        if self.began is not None:
            self.began["readings"].append(reading)

    def stop_measuring(self):
        began, self.began = self.began, None
        if began is not None:
            from .load_meter import profiler
            meter = profiler(self.plugin)
            if self.reading in meter.listeners:
                meter.listeners.remove(self.reading)
            if self.plugin.player is not None:
                meter.update()
        return began

    def measured(self):
        """The player closed, or it was long enough: what the meter saw becomes lines, and they go."""
        began = self.stop_measuring()
        if began is None or not active(self.plugin):
            return
        from . import graphics
        from .load_meter import profiler
        from .styles import DESIGN_CHOICES, design_of
        meter = profiler(self.plugin)
        frames, late = meter.frames_seen - began["frames"], meter.frames_late - began["late"]
        if frames < FRAMES:
            return
        design = design_of(self.plugin)
        parts = ["player open %d s: %s, graphics %s, frames %d, late %.1f%%, hitches %d" % (
            time.time() - began["at"], dict(DESIGN_CHOICES).get(design, design), graphics.level(self.plugin), frames,
            100.0 * late / frames, meter.hitch_count - began["hitches"])]
        for key, form in (("frame", "%.1f ms"), ("cpu", "%.0f%%"), ("ui", "%.0f%%"), ("render", "%.0f%%")):
            values = [r[key] for r in began["readings"] if r.get(key) is not None]
            if values:
                parts.append("%s %s, at most %s" % (key, form % (sum(values) / len(values)), form % max(values)))
        others = meter.busiest(6)
        if others:
            parts.append("others " + ", ".join("%s %.0f%%" % each for each in others))
        found = sorted((h for h in meter.hitches if h["at"] >= began["at"]), key=lambda h: -h["ms"])[:HITCHES]
        self.add("; ".join(parts), *("hitch %d ms: %s %d ms, tab %s, %s" % (h["ms"], h["phase"], h["part"], h["tab"] or "-",
                                                                          h["who"] or "?") for h in found))
        self.send()

    # -- sending

    def send(self):
        if self.gone or not active(self.plugin) or self.sending or not self.lines:
            return
        if self.sent_at is not None and time.monotonic() - self.sent_at < SEND_EVERY:
            return  # they go with the next report
        device = "%s %s" % (jclass("android.os.Build").MODEL, phone_id(self.plugin))
        with self.lock:
            lines = list(self.lines)
        self.sending = True
        self.sent_at = time.monotonic()
        threading.Thread(target=self._post, args=(device, lines), name="sculpt-report", daemon=True).start()

    def _post(self, device, gathered):
        from .devmode import info_text
        try:
            about = pieces(" | ".join(info_text(self.plugin).split("\n")))
            lines = ([(time.time(), part) for part in about] + gathered)[:LINES]
            body = {"device": device, "lines": [{"ts": time.strftime("%m-%d %H:%M:%S", time.localtime(at)), "tag": "report",
                                                 "msg": text, "source": "succubus_player"} for at, text in lines]}
            request = urllib.request.Request(SERVER, json.dumps(body, ensure_ascii=False).encode("utf-8"), {
                "Content-Type": "application/json; charset=utf-8", "User-Agent": "SuccubusPlayer/" + VERSION})
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read(1024)
            with self.lock:
                self.lines = [line for line in self.lines if line not in gathered]
            self.last = "\n".join([device] + [line["ts"] + "  " + line["msg"] for line in body["lines"]])
            if self.exits_at is not None:
                self.plugin.set_setting(EXITS_AT, self.exits_at)
                self.exits_at = None
            _log("telemetry: %d lines sent" % len(lines))
        except Exception as e:
            _log("telemetry: not sent: %s" % type(e).__name__)  # they stay for the next report
        finally:
            self.sending = False


def reporter(plugin):
    made = getattr(plugin, "_reporter", None)
    if made is None:
        made = plugin._reporter = Reporter(plugin)
    return made


# -- what the plugin and the player call: never an error of their own

def _safely(work):
    try:
        work()
    except Exception as e:
        _log("telemetry: %s: %s" % (type(e).__name__, e))


def started(plugin):
    if not active(plugin):
        return
    made = reporter(plugin)

    def begin():
        if not made.gone and active(plugin):
            made.look_at_exits()
            made.send()

    run_on_ui_thread(lambda: _safely(begin), FIRST_AFTER * 1000)


def stopped(plugin):
    """The plugin is unloaded, an update too: the new one reports from here on."""
    made = getattr(plugin, "_reporter", None)
    if made is not None:
        made.gone = True


def failed(plugin, name, exc):
    _safely(lambda: reporter(plugin).error(name, exc))


def player_opened(plugin):
    if not SERVER or not dev_build():
        return

    def begin():
        player = plugin.player
        if player is None:
            return
        if not plugin.get_setting(TOLD, False):
            tell(plugin, player)
        else:
            reporter(plugin).measure()

    run_on_ui_thread(lambda: _safely(begin), 1200)


def player_closed(plugin):
    if getattr(plugin, "_reporter", None) is not None:  # after the closing animation: it must not cost it a frame
        run_on_ui_thread(lambda: _safely(reporter(plugin).measured), 2000)


# -- what the listener is told

def words():
    """What is sent, for the sheets and the switch: the same words everywhere."""
    from .i18n import tr
    return tr("Модель телефона, версии Android и клиента, модули, включённые функции, плавность плеера, занятые потоки и что его "
              "тормозило (бывает имя другого плагина), ошибки плеера и вылеты Telegram. Песен, поиска, чатов и аккаунта там нет.")


def switch_row(sheet, player, changed):
    """The switch in a sheet, on from the start: BroNik 2026-12-23, who turns Dev builds on without looking tests them."""
    from .ext_ui import make_switch
    from .i18n import tr
    from .speed import _SwitchOwner
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    row = LinearLayout(sheet.context)
    row.setGravity(16)
    texts = LinearLayout(sheet.context)
    texts.setOrientation(1)
    title = sheet.label(15, sheet.colors.text, bold=True)
    title.setText(tr("Отправлять отчёты разработчикам"))
    texts.addView(title)
    hint = sheet.label(13, sheet.colors.soft)
    hint.setText(words())
    texts.addView(hint)
    row.addView(texts, Params(0, -2, 1.0))
    switch, listener = make_switch(_SwitchOwner(sheet.context, sheet.colors, player), True, changed,
                                   tr("Отправлять отчёты разработчикам"))
    own = switch.getLayoutParams()
    at = Params(own.width, own.height) if own is not None else Params(-2, -2)
    at.leftMargin = _dp(12)
    row.addView(switch, at)
    sheet.view(row)
    return listener


def tell(plugin, player):
    """Once, for who was on the Dev channel before the reports: nothing is sent until this sheet was on the screen."""
    from .i18n import tr
    from .sheets import Sheet
    kept = {"on": True}
    sheet = Sheet(player.context, player, on_close=lambda: answer(plugin, kept["on"]))
    sheet.icon(("msg_report", "msg_info"))
    sheet.title(tr("Dev-сборка отправляет отчёты"))
    sheet.text(tr("По ним авторы чинят лаги и вылеты. Передумаешь: «Настройки» → «Обновления»."))
    kept["switch"] = switch_row(sheet, player, lambda on: kept.update(on=bool(on)))
    sheet.button(tr("Понятно"))
    sheet.show()
