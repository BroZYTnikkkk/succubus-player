# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The load on the phone (BroNik 2026-12-16: "профайлер, чтобы проверять как сильно плеер нагружает телефон"):
frames of the player's window from Android's FrameMetrics (sculpt.Prof), the CPU of the app, of its UI thread and
of its RenderThread from /proc, the memory; once a second, on a thread of its own. A plate over the player
(sculpt.ProfView) shows the last frames as a chart and the numbers while the player is used. A frame the eye sees is
kept as a hitch: when, how long, in which tab, what held it (P-193). "Check the effects" turns each effect off for a
few seconds and measures what it saves, so a slow phone knows what to switch off (Settings -> Graphics -> Own).

It runs only while its screen is open, its plate is on or a check runs."""

import gc
import os
import re
import sys
import threading
import time

from android_utils import copy_to_clipboard, run_on_ui_thread
from java import dynamic_proxy, jclass
from java.lang import Boolean as JBoolean, Integer as JInteger

from .i18n import tr
from .common import PANEL_ACTIVE, PANEL_TABS, _dp, _log, sculpt_method
from .rows import RemoteRows

TICK = 1.0  # seconds between readings
KEEP = 30  # readings kept
SETTLE = 2  # readings left out after an effect is switched (the player rebuilding what changed)
MEASURE = 4  # readings each step of the check measures
SKIP_IN_CHECK = ("cut_tab_glow",)  # moves only under an open tab, which the check does not show
REPEAT = 3  # effects between two measures of "everything on": the phone warms up and the song changes meanwhile
HITCHES = 60  # kept for the screen and the report
SHOWN = 8  # of them on the screen
THREADS_EVERY = 5.0  # seconds between two looks at all the threads
THREADS_SHOWN = 8
FRESH = 6.0  # seconds the plate speaks about a hitch
CLEANED = 0.15  # seconds after a garbage collection a silence of the UI thread is still its doing

PHASES = {"wait": "главный поток занят", "touch": "касания", "anim": "анимация", "layout": "раскладка",
          "draw": "рисование", "gpu": "отрисовка"}  # sculpt.Prof's names


class Namer(dynamic_proxy(jclass("java.util.concurrent.Callable"))):
    """The Python line the UI thread is in, for a hitch: sculpt.Prof's watcher asks while that thread is silent."""

    def __init__(self, ident):
        super().__init__()
        self.ident = ident
        self.cleanups = self.count()
        self.cleaned_at = 0.0

    @staticmethod
    def count():
        """Python's full garbage collections so far (a counter, read only)."""
        return gc.get_stats()[-1]["collections"]

    def look(self):
        count = self.count()
        if count != self.cleanups:
            self.cleanups, self.cleaned_at = count, time.monotonic()

    def call(self):
        # a full collection stops all Python for 70-90 ms, wherever its thread was: that line did nothing wrong
        # (Twentis's report of 2026-12-23 blamed the rows of Settings, P-229)
        self.look()
        if time.monotonic() - self.cleaned_at < CLEANED:
            return "Python: garbage collection"
        frame = sys._current_frames().get(self.ident)
        while frame is not None:
            path = frame.f_code.co_filename
            if "/plugins/" in path and "/load_meter.py" not in path:
                module = os.path.splitext(os.path.basename(path))[0]
                if module == "__init__":
                    module = os.path.basename(os.path.dirname(path))
                return "%s.%s:%d" % (module, frame.f_code.co_name, frame.f_lineno)
            frame = frame.f_back
        return ""


def _ticks(path):
    """utime + stime of a /proc stat file, in clock ticks; None when it cannot be read."""
    try:
        with open(path) as f:
            text = f.read()
        fields = text[text.rindex(")") + 2:].split()
        return int(fields[11]) + int(fields[12])
    except Exception:
        return None


def _thread_label(name, python):
    """A thread for the report: a Python one by the code it runs, any other by its name up to the first space or digit
    (OkHttp's hold the address, a pool's the number)."""
    if python is not None and not isinstance(python, threading._DummyThread):  # that: a Java thread that calls Python
        work = getattr(python, "_target", None) or getattr(python, "run", None)
        module = (getattr(work, "__module__", None) or type(python).__module__ or "?").split(".")
        return "Python %s.%s" % (module[-1], getattr(work, "__name__", "?"))
    return re.split(r"[\s\d:/#]", name, maxsplit=1)[0].rstrip("-_") or name[:3]


def _thread_name(tid):
    try:
        with open("/proc/self/task/%s/comm" % tid) as f:
            return f.read().strip()
    except Exception:
        return ""


def _playing():
    """True while a song plays (not paused); None when it cannot be told."""
    try:
        controller = jclass("org.telegram.messenger.MediaController").getInstance()
        return controller.getPlayingMessageObject() is not None and not controller.isMessagePaused()
    except Exception:
        return None


class Profiler:
    """One per plugin (profiler(plugin)): readings for the listeners (its screen) and the plate."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.listeners = []
        self.readings = []
        self.running = False
        self.frames = False
        self.window = None
        self.namer = None
        self.hud = False  # the plate is on the player's window
        self.render_tid = None
        self.clear()
        self.check = None  # the effects check while it runs: {"steps", "at", "seen", "sums", "results"}
        self.results = None  # the last check: [(flag, cpu saved, ms saved)]
        self.clock = 100
        try:
            self.clock = int(os.sysconf("SC_CLK_TCK")) or 100
        except Exception:
            pass

    def clear(self):
        """Forgets what was counted: the frames, the late ones and the hitches (newest last)."""
        self.frames_seen = self.frames_late = self.hitch_count = 0
        self.hitches = []  # {"at", "ms", "phase", "part", "who", "tab"}
        self.threads = {}  # who used the processor (_thread_label) -> ticks
        self.threads_span = 0.0  # over so many seconds

    # -- on and off

    def hud_wanted(self):
        return bool(self.plugin.get_setting("prof_hud", False)) or self.check is not None

    def update(self):
        """Starts or stops after a listener or the plate's setting changed, or the player opened or closed."""
        player = self.plugin.player
        if (self.listeners or self.hud_wanted()) and player is not None:
            self.start(player)
        else:
            self.stop()
        self.place_hud()

    def start(self, player):
        try:
            window = player.sheet.getWindow()
        except Exception:
            window = None
        if self.running and window is self.window:
            return
        self.stop()
        self.window = window
        frames = False
        begin = sculpt_method("sculpt.Prof", "start")
        if begin is not None and window is not None:
            try:
                frames = bool(begin.invoke(None, window))
            except Exception as e:
                _log("profiler: frames: %s" % e)
            rate = 60.0
            try:
                rate = float(window.getWindowManager().getDefaultDisplay().getRefreshRate()) or 60.0
            except Exception:
                pass
            budget = sculpt_method("sculpt.Prof", "budget")
            if budget is not None:
                budget.invoke(None, jclass("java.lang.Long")(int(1e9 / max(30.0, rate))))
            namer = sculpt_method("sculpt.Prof", "python")
            if frames and namer is not None:
                def name():
                    if self.running:
                        self.namer = Namer(threading.get_ident())
                        namer.invoke(None, self.namer)

                run_on_ui_thread(name)
        self.frames = frames
        self.running = True
        self.readings = []
        threading.Thread(target=self.loop, name="sculpt-prof", daemon=True).start()
        _log("profiler: on (frames %s)" % frames)

    def stop(self):
        if not self.running:
            return
        self.running = False
        finish = sculpt_method("sculpt.Prof", "stop")
        if finish is not None:
            try:
                finish.invoke(None)
            except Exception:
                pass
        self.window = self.namer = None
        if self.check is not None:
            self.end_check(tr("Проверка прервана: плеер закрыли."))
        _log("profiler: off")

    def player_gone(self):
        if self.check is not None:
            self.check = None
            self.plugin.power.test_cut = None
            self.plugin.power.refresh(notify=False)
        self.stop()
        self.drop_hud("forget")

    # -- readings

    def loop(self):
        take = sculpt_method("sculpt.Prof", "take")
        bumps = sculpt_method("sculpt.Prof", "hitches")
        busy = sculpt_method("sculpt.Prof", "threads")
        last = asked = None
        while self.running:
            started = time.time()
            if busy is not None and (asked is None or started - asked >= THREADS_EVERY):
                self.note_threads(str(busy.invoke(None)), None if asked is None else started - asked)
                asked = started
            namer = self.namer
            if namer is not None:
                namer.look()
            now = (time.time(), _ticks("/proc/self/stat"), _ticks("/proc/self/task/%d/stat" % os.getpid()),
                   self.render_ticks())
            line = None
            if take is not None and self.frames:
                try:
                    line = str(take.invoke(None))
                    self.note_hitches(str(bumps.invoke(None)) if bumps is not None else "")
                except Exception:
                    line = None
            if last is not None:
                reading = self.reading(last, now, line)
                if reading is not None:
                    run_on_ui_thread(lambda r=reading: self.running and self.publish(r))
            last = now
            time.sleep(max(0.2, TICK - (time.time() - started)))

    def note_threads(self, text, span):
        """The UI thread's Python waits for any other busy with Python: a report has to name them (P-235)."""
        if span is None or span > 3 * THREADS_EVERY:  # the first look, or the meter stood still
            return
        python = {str(t.native_id): t for t in threading.enumerate()}
        main = str(os.getpid())
        for line in text.splitlines():
            tid, ticks, name = line.split("|", 2)
            label = "UI" if tid == main else _thread_label(name, python.get(tid))
            self.threads[label] = self.threads.get(label, 0) + int(ticks)
        self.threads_span += span

    def busiest(self, count):
        """[(who, % of a core)], the UI thread and RenderThread left out: they have their own lines."""
        if self.threads_span < THREADS_EVERY:
            return []
        shares = [(who, 100.0 * ticks / self.clock / self.threads_span) for who, ticks in self.threads.items()
                  if who not in ("UI", "RenderThread")]
        return [each for each in sorted(shares, key=lambda each: -each[1])[:count] if each[1] >= 1.0]

    def note_hitches(self, text):
        player = self.plugin.player
        tab = getattr(player, "active_tab", None)
        for line in text.split("\n") if text else ():
            at, ms, phase, part, who = line.split("|", 4)
            self.hitches.append({"at": int(at) / 1000.0, "ms": int(ms), "phase": phase, "part": int(part), "who": who,
                                 "tab": PANEL_TABS[tab][0] if tab is not None and 0 <= tab < len(PANEL_TABS) else ""})
            self.hitch_count += 1
        del self.hitches[:-HITCHES]

    def render_ticks(self):
        if self.render_tid is None:
            try:
                for tid in os.listdir("/proc/self/task"):
                    if _thread_name(tid) == "RenderThread":
                        self.render_tid = tid
                        break
            except Exception:
                pass
            if self.render_tid is None:
                return None
        return _ticks("/proc/self/task/%s/stat" % self.render_tid)

    def reading(self, last, now, line):
        span = now[0] - last[0]
        if span <= 0:
            return None

        def share(i):
            if now[i] is None or last[i] is None:
                return None
            return 100.0 * (now[i] - last[i]) / self.clock / span  # % of one core

        reading = {"cpu": share(1), "ui": share(2), "render": share(3)}
        if line:
            frames, janky, total, worst, layout, draw, render, wait = [int(v) for v in line.split()]
            reading["fps"] = frames / span
            self.frames_seen += frames
            self.frames_late += janky
            if frames:
                reading["frame"] = total / frames / 1e6
                reading["janky"] = 100.0 * janky / frames
                reading["worst"] = worst / 1e6
                reading["layout"] = layout / frames / 1e6
                reading["draw"] = draw / frames / 1e6
                reading["gpu"] = render / frames / 1e6
                reading["wait"] = wait / frames / 1e6
        try:
            runtime = jclass("java.lang.Runtime").getRuntime()
            reading["heap"] = (int(runtime.totalMemory()) - int(runtime.freeMemory())) / 1048576.0
            reading["native"] = int(jclass("android.os.Debug").getNativeHeapAllocatedSize()) / 1048576.0
        except Exception:
            pass
        return reading

    def publish(self, reading):
        self.readings.append(reading)
        del self.readings[:-KEEP]
        if self.check is not None:
            self.step_check(reading)
        for listener in list(self.listeners):
            try:
                listener(reading)
            except Exception as e:
                _log("profiler: listener: %s" % e)
        self.paint_hud(reading)

    # -- the plate over the player

    def place_hud(self):
        player = self.plugin.player
        if player is None or not self.running or not self.hud_wanted():
            self.drop_hud()
            return
        show = sculpt_method("sculpt.ProfView", "show")
        if show is None:
            return
        try:
            resources = player.context.getResources()
            at = resources.getIdentifier("status_bar_height", "dimen", "android")
            top = int(resources.getDimensionPixelSize(at)) if at else 0
            colors = self.plugin.sheet_fields.get(player.sheet, "colors")
            accent = int(colors.accent) if colors is not None else -1
            show.invoke(None, player.sheet.getWindow().getDecorView(), JInteger(top + _dp(4)), JInteger(accent))
            self.hud = True
        except Exception as e:
            _log("profiler: no window for the plate: %s" % e)

    def drop_hud(self, way="hide"):
        hide = sculpt_method("sculpt.ProfView", way) if self.hud else None
        self.hud = False
        if hide is not None:
            hide.invoke(None)

    def paint_hud(self, reading):
        if not self.hud:
            return
        last = self.hitches[-1] if self.hitches else None
        alarm = self.check is None and last is not None and time.time() - last["at"] < FRESH
        if self.check is not None:
            third = self.check_line()
        elif alarm:
            third = tr("Рывок %s") % hitch_line(last)
        else:
            third = tr("Рывков с начала замера: %d") % self.hitch_count
        words = sculpt_method("sculpt.ProfView", "words")
        if words is not None:
            words.invoke(None, summary_line(reading), cpu_line(reading), third, JBoolean(bool(alarm)))

    # -- the report

    def report(self):
        """What was measured as plain English text, like devmode's bug report: to paste into a message."""
        from . import devmode, graphics
        from .styles import DESIGN_CHOICES, design_of
        design = design_of(self.plugin)
        lines = [devmode.info_text(self.plugin), "",
                 "Design: %s" % dict(DESIGN_CHOICES).get(design, design),
                 "Graphics level: %s" % graphics.level(self.plugin),
                 "Frames: %d, late %d (%.1f%%), hitches %d" % (self.frames_seen, self.frames_late, self.late_share(),
                                                               self.hitch_count)]
        for title, key, form in (("Frame, ms", "frame", "%.1f"), ("CPU, %", "cpu", "%.0f"), ("UI thread, %", "ui", "%.0f"),
                                 ("RenderThread, %", "render", "%.0f")):
            values = [r[key] for r in self.readings if r.get(key) is not None]
            if values:
                lines.append("%s: %s on average, %s at most (last %d s)" % (
                    title, form % (sum(values) / len(values)), form % max(values), len(values)))
        others = self.busiest(THREADS_SHOWN)
        if others:
            lines.append("Other threads, %: " + ", ".join("%s %.0f" % each for each in others))
        if self.hitches:
            lines += ["", "Hitches (time, ms, what held the frame, where):"]
            for h in reversed(self.hitches):
                lines.append("%s  %d  %s %d ms  %s  %s" % (time.strftime("%H:%M:%S", time.localtime(h["at"])), h["ms"],
                                                          h["phase"], h["part"], h["tab"], h["who"]))
        if self.results:
            lines += ["", "Effects (CPU of one core saved without it):"]
            lines += ["%s  %.1f%%%s" % (flag[4:], cpu, "" if sure else "  (within the error)")
                      for flag, cpu, _ms, sure in self.results]
        return "\n".join(lines)

    def late_share(self):
        return 100.0 * self.frames_late / self.frames_seen if self.frames_seen else 0.0

    # -- the effects check

    def start_check(self):
        """Shows the player and turns each effect off for a moment, measuring what it saves; the music must play.
        Returns why it cannot start, or None."""
        from . import graphics
        player = self.plugin.player
        if player is None:
            return tr("Открой плеер.")
        if self.check is not None:
            return tr("Проверка уже идёт.")
        if _playing() is False:
            return tr("Включи музыку: без неё эффекты стоят и мерить нечего.")
        power = self.plugin.power
        steps = [None] + [flag for flag in graphics.FLAGS
                          if flag not in SKIP_IN_CHECK and not getattr(power, flag, False)]
        if len(steps) == 1:
            return tr("Все эффекты уже выключены уровнем графики: проверять нечего.")
        flags, steps = steps[1:], [None]
        for i in range(0, len(flags), REPEAT):
            steps += flags[i:i + REPEAT] + [None]
        self.check = {"steps": steps, "at": 0, "seen": 0, "sums": {}, "results": []}
        player.show_tab(PANEL_ACTIVE)
        self.update()
        self.switch_effect(None)
        _log("profiler: check of %d effects" % len(flags))
        return None

    def switch_effect(self, flag):
        power = self.plugin.power
        power.test_cut = flag
        power.refresh()  # applies the change to the open player

    def step_check(self, reading):
        check = self.check
        check["seen"] += 1
        if check["seen"] <= SETTLE:
            return
        sums = check["sums"]
        for key in ("ui", "render", "frame"):
            if reading.get(key) is not None:
                sums[key] = sums.get(key, 0.0) + reading[key]
                sums[key + "#"] = sums.get(key + "#", 0) + 1
        if check["seen"] < SETTLE + MEASURE:
            return
        cpu = sum(sums.get(k, 0.0) / max(1, sums.get(k + "#", 0)) for k in ("ui", "render"))
        frame = sums["frame"] / sums["frame#"] if sums.get("frame#") else None
        check["results"].append((check["steps"][check["at"]], cpu, frame))
        check["at"] += 1
        check["seen"] = 0
        check["sums"] = {}
        if _playing() is False:
            self.end_check(tr("Проверка прервана: музыка на паузе."))
            return
        if check["at"] >= len(check["steps"]):
            self.end_check(None)
            return
        self.switch_effect(check["steps"][check["at"]])

    def end_check(self, problem):
        check, self.check = self.check, None
        self.switch_effect(None)
        if problem is None and check is not None and check["results"]:
            results = savings(check["results"])
            self.results = results
            _log("profiler: check: %s" % ", ".join("%s %.1f%%" % (flag[4:], cpu) for flag, cpu, _ms, _sure in results))
        player = self.plugin.player
        if player is not None:
            self.plugin.bulletin(player.sheet, "info", problem or tr("Проверка окончена: результат в «Нагрузке на телефон»."))
        self.update()

    def check_line(self):
        from . import graphics
        check = self.check
        flag = check["steps"][min(check["at"], len(check["steps"]) - 1)]
        titles = dict((f, t) for f, t, _ in graphics.EFFECTS)
        name = tr("всё включено") if flag is None else tr("без: %s") % tr(titles.get(flag, flag)).lower()
        return tr("Проверка %d/%d: %s") % (check["at"] + 1, len(check["steps"]), name)


def savings(measures):
    """[(flag or None for everything on, cpu, frame ms)] in the order measured -> [(flag, cpu saved, ms saved, sure)],
    the largest first. An effect is compared with "everything on" of its own moment, between the two measures around
    it; sure: it saves more than those measures differ from each other."""
    bases = [i for i, m in enumerate(measures) if m[0] is None]
    error = max([abs(measures[a][1] - measures[b][1]) / 2.0 for a, b in zip(bases, bases[1:])] + [0.5])
    results = []
    for i, (flag, cpu, frame) in enumerate(measures):
        if flag is None:
            continue
        before = max(b for b in bases if b < i)
        after = min([b for b in bases if b > i] or [before])
        part = (i - before) / float(after - before) if after != before else 0.0

        def base(k):
            a, b = measures[before][k], measures[after][k]
            return None if a is None or b is None else a + (b - a) * part

        ms = base(2)
        saved = base(1) - cpu
        results.append((flag, saved, ms - frame if ms is not None and frame is not None else None, saved > error))
    results.sort(key=lambda item: -item[1])
    return results


def hitch_line(hitch):
    """One hitch for people: how long and what held it."""
    line = tr("%d мс: %s") % (hitch["ms"], tr(PHASES.get(hitch["phase"], hitch["phase"])))
    return "%s · %s" % (line, hitch["who"]) if hitch["who"] else line


def verdict(profiler_):
    """The whole measure in one word and the numbers behind it."""
    if profiler_.frames_seen < 30:
        return tr("Пока мало кадров"), tr("Включи плашку и попользуйся плеером.")
    late = profiler_.late_share()
    bumps = 60.0 * profiler_.hitch_count / max(profiler_.frames_seen, 1)  # hitches for a second of movement at 60
    word = tr("Плавно") if late < 5 and bumps < 0.2 else tr("Иногда дёргается") if late < 20 and bumps < 1 \
        else tr("Тормозит")
    return word, tr("Опоздало %s%% кадров, рывков: %d") % (("%.1f" % late).replace(".", ","), profiler_.hitch_count)


def summary_line(reading):
    if reading.get("frame") is None:
        return tr("кадров нет: на экране ничего не меняется")
    return tr("%d к/с · кадр %d мс · худший %d мс") % (round(reading.get("fps", 0)), round(reading["frame"]),
                                                      round(reading.get("worst", 0)))


def cpu_line(reading):
    def pct(key):
        value = reading.get(key)
        return "%d%%" % round(value) if value is not None else "—"

    return tr("ЦП %s (UI %s, рендер %s) · %d МБ") % (pct("cpu"), pct("ui"), pct("render"),
                                                    round(reading.get("heap", 0) + reading.get("native", 0)))


def profiler(plugin):
    current = getattr(plugin, "_profiler", None)
    if current is None:
        current = plugin._profiler = Profiler(plugin)
    return current


def player_opened(plugin):
    """The plate's setting is on: the numbers come back with each opening of the player."""
    if plugin.get_setting("prof_hud", False):
        run_on_ui_thread(lambda: profiler(plugin).update(), 600)


def player_closed(plugin):
    current = getattr(plugin, "_profiler", None)
    if current is not None:
        current.player_gone()


class ProfilerScreen(RemoteRows):
    """Settings -> Graphics -> Load on the phone: the numbers now, the plate over the player, the effects check."""

    ROWS = (("fps", "Кадров в секунду"), ("frame", "Время кадра"), ("worst", "Самый долгий кадр"),
            ("janky", "Опоздавших кадров"), ("cpu", "Процессор, всё приложение"), ("memory", "Память"))
    PARTS = (("wait", "Главный поток до раскладки"), ("layout", "Раскладка"), ("draw", "Рисование"),
             ("gpu", "Отрисовка (RenderThread)"), ("ui", "Процессор: главный поток"),
             ("render", "Процессор: поток отрисовки"))

    def __init__(self, owner):
        super().__init__(owner, tr("Нагрузка на телефон"))
        self.plugin = owner.plugin
        self.profiler = profiler(self.plugin)
        self.values = {}
        self.word = self.why = None  # the verdict's two lines
        self.shown = None
        self.page()
        self.start_body()
        self.show()
        self.listener = lambda reading: self.alive and self.paint(reading)
        self.profiler.listeners.append(self.listener)
        self.profiler.update()

    def show(self):
        from . import graphics
        self.clear_body()
        self.values = {}
        meter = self.profiler
        switch = self.switch(bool(self.plugin.get_setting("prof_hud", False)), self.hud_switched,
                             tr("Показывать поверх плеера"))
        hud_host = self.body
        if self._is_m3e():
            hud_host = self.card(self.body)
            hlp = hud_host.getLayoutParams()
            if hlp is not None:
                hlp.topMargin = _dp(8)
                hud_host.setLayoutParams(hlp)
        self.item_row(hud_host, tr("Показывать поверх плеера"),
                      tr("График кадров и числа сверху, пока открыт плеер. Нажатия проходят сквозь плашку."),
                      trailing=switch)

        self.section(self.body, tr("Итог замера"))
        plate = self.card(self.body)
        word, why = verdict(meter)
        _row, self.word, self.why = self.item_row(plate, word, why)
        for hitch in reversed(meter.hitches[-SHOWN:]):
            where = [time.strftime("%H:%M:%S", time.localtime(hitch["at"]))] + [hitch["tab"]] * bool(hitch["tab"])
            self.item_row(plate, tr("Рывок %s") % tr("%d мс: %s") % (
                hitch["ms"], tr(PHASES.get(hitch["phase"], hitch["phase"]))),
                " · ".join(where + [hitch["who"]] * bool(hitch["who"])))
        self.note(self.body, tr("Рывок — кадр, который видно глазом. Рядом — что его задержало и в какой вкладке. "
                                "Считается, пока включена плашка или открыт этот экран."))
        row = jclass("android.widget.LinearLayout")(self.owner.context)
        row.addView(self.pill(tr("Скопировать отчёт"), True, self.copy_report))
        gap = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
        gap.setMarginStart(_dp(8))
        row.addView(self.pill(tr("Начать заново"), False, self.start_over), gap)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(20), _dp(12), _dp(20), _dp(4))
        self.body.addView(row, place)

        for title, rows in ((tr("Сейчас"), self.ROWS), (tr("Из чего складывается кадр"), self.PARTS)):
            self.section(self.body, title)
            plate = self.card(self.body)
            for key, name in rows:
                _row, _title, value = self.item_row(plate, tr(name), "…")
                self.values[key] = value
        self.note(self.body, tr("Процессор — в процентах одного ядра. Числа общие для всего приложения: другие плагины "
                                "тоже рисуют. Здесь видно сам этот экран, а плеер — по плашке поверх него."))

        self.section(self.body, tr("Что нагружает"))
        self.note(self.body, tr("Плеер откроется, и эффекты по очереди выключатся, примерно на 6 секунд каждый. Музыка "
                                "должна играть. В конце видно, сколько процессора освобождает каждый эффект."), top=4)
        button = self.pill(tr("Проверить эффекты"), True, self.run_check)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
        place.setMargins(_dp(20), _dp(12), _dp(20), _dp(4))
        self.body.addView(button, place)
        results = self.shown = self.profiler.results
        if results:
            titles = dict((flag, title) for flag, title, _ in graphics.EFFECTS)
            plate = self.card(self.body, tr("Последняя проверка"))
            for flag, cpu, ms, sure in results:
                words = [tr("−%d%% процессора") % round(cpu) if sure else tr("почти ничего")]
                if sure and ms is not None and ms >= 0.1:
                    words.append(tr("−%.1f мс на кадр") % ms)
                self.item_row(plate, tr(titles.get(flag, flag)), ", ".join(words))
            self.note(self.body, tr("Выключить эффект: Графика и заряд → Уровень графики → «Своя» (шестерёнка справа)."))

    def paint(self, reading):
        if self.profiler.results is not self.shown:
            self.show()  # a check ended while this screen waited behind the player
        def put(key, text):
            view = self.values.get(key)
            if view is not None:
                view.setText(text)

        none = tr("нет данных")
        put("fps", "%d" % round(reading["fps"]) if "fps" in reading else none)
        if self.word is not None:
            word, why = verdict(self.profiler)
            self.word.setText(word)
            self.why.setText(why)
        for key in ("frame", "worst", "wait", "layout", "draw", "gpu"):
            put(key, tr("%.1f мс") % reading[key] if reading.get(key) is not None else none)
        put("janky", "%d%%" % round(reading["janky"]) if reading.get("janky") is not None else none)
        for key in ("cpu", "ui", "render"):
            put(key, "%d%%" % round(reading[key]) if reading.get(key) is not None else none)
        if "heap" in reading:
            put("memory", tr("Java %d МБ, нативная %d МБ") % (round(reading["heap"]), round(reading.get("native", 0))))

    def copy_report(self):
        copy_to_clipboard(self.profiler.report())
        self.say(tr("Отчёт скопирован: вставь его в сообщение авторам."), "info")

    def start_over(self):
        self.profiler.clear()
        self.show()

    def hud_switched(self, on):
        self.plugin.set_setting("prof_hud", bool(on))
        self.profiler.update()

    def run_check(self):
        problem = self.profiler.start_check()
        if problem:
            self.say(problem)

    def refresh(self):
        self.show()  # back to the screen: the last check's results

    def dispose(self):
        if self.listener in self.profiler.listeners:
            self.profiler.listeners.remove(self.listener)
        self.profiler.update()
        super().dispose()
