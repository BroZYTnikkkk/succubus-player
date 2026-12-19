# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The load on the phone (BroNik 2026-12-16: "профайлер, чтобы проверять как сильно плеер нагружает телефон"):
frames of the player's window from Android's FrameMetrics (sculpt.Prof), the CPU of the app, of its UI thread and
of its RenderThread from /proc, the memory; once a second, on a thread of its own. A plate over the player shows the
numbers while the player is used; "Check the effects" turns each effect off for a few seconds and measures what
it saves, so a slow phone knows what to switch off (Settings -> Graphics -> Own).

It runs only while its screen is open, its plate is on or a check runs."""

import os
import threading
import time

from android_utils import run_on_ui_thread
from java import jclass

from .i18n import tr
from .common import PANEL_ACTIVE, _dp, _log, sculpt_method
from .rows import RemoteRows

TICK = 1.0  # seconds between readings
KEEP = 30  # readings kept
SETTLE = 2  # readings left out after an effect is switched (the player rebuilding what changed)
MEASURE = 4  # readings each step of the check measures
SKIP_IN_CHECK = ("cut_tab_glow",)  # moves only under an open tab, which the check does not show


def _ticks(path):
    """utime + stime of a /proc stat file, in clock ticks; None when it cannot be read."""
    try:
        with open(path) as f:
            text = f.read()
        fields = text[text.rindex(")") + 2:].split()
        return int(fields[11]) + int(fields[12])
    except Exception:
        return None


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
        self.hud = None
        self.render_tid = None
        self.check = None  # the effects check while it runs: {"steps", "at", "seen", "sums", "results"}
        self.results = None  # the last check: [(flag, cpu saved, ms saved)]
        self.clock = 100
        try:
            self.clock = int(os.sysconf("SC_CLK_TCK")) or 100
        except Exception:
            pass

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
        self.window = None
        if self.check is not None:
            self.end_check(tr("Проверка прервана: плеер закрыли."))
        _log("profiler: off")

    def player_gone(self):
        if self.check is not None:
            self.check = None
            self.plugin.power.test_cut = None
            self.plugin.power.refresh(notify=False)
        self.stop()
        self.hud = None

    # -- readings

    def loop(self):
        take = sculpt_method("sculpt.Prof", "take")
        last = None
        while self.running:
            started = time.time()
            now = (time.time(), _ticks("/proc/self/stat"), _ticks("/proc/self/task/%d/stat" % os.getpid()),
                   self.render_ticks())
            line = None
            if take is not None and self.frames:
                try:
                    line = str(take.invoke(None))
                except Exception:
                    line = None
            if last is not None:
                reading = self.reading(last, now, line)
                if reading is not None:
                    run_on_ui_thread(lambda r=reading: self.running and self.publish(r))
            last = now
            time.sleep(max(0.2, TICK - (time.time() - started)))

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
            frames, janky, total, worst, layout, draw, render, _inputs = [int(v) for v in line.split()]
            reading["fps"] = frames / span
            if frames:
                reading["frame"] = total / frames / 1e6
                reading["janky"] = 100.0 * janky / frames
                reading["worst"] = worst / 1e6
                reading["layout"] = layout / frames / 1e6
                reading["draw"] = draw / frames / 1e6
                reading["gpu"] = render / frames / 1e6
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
            if self.hud is not None:
                self.hud.setVisibility(8)
            return
        if self.hud is None or self.hud.getParent() is None:
            try:
                decor = player.sheet.getWindow().getDecorView()
            except Exception as e:
                _log("profiler: no window for the plate: %s" % e)
                return
            context = player.context
            hud = jclass("android.widget.TextView")(context)
            hud.setTextSize(1, 11.0)
            hud.setTypeface(jclass("android.graphics.Typeface").MONOSPACE)
            hud.setTextColor(-1)
            hud.setGravity(17)
            hud.setMaxLines(3)
            plate = jclass("android.graphics.drawable.GradientDrawable")()
            plate.setCornerRadius(_dp(12))
            plate.setColors([-872415232, -872415232])  # 0xCC000000; setColors, not setColor (CLAUDE.md)
            hud.setBackground(plate)
            hud.setClickable(False)
            hud.setFocusable(False)
            # a fixed size: new words only redraw it, they do not lay out the window (CLAUDE.md)
            params = jclass("android.widget.FrameLayout$LayoutParams")(_dp(300), _dp(54), 49)  # top | center
            top = 0
            try:
                resources = context.getResources()
                at = resources.getIdentifier("status_bar_height", "dimen", "android")
                top = int(resources.getDimensionPixelSize(at)) if at else 0
            except Exception:
                pass
            params.topMargin = top + _dp(4)
            decor.addView(hud, params)
            self.hud = hud
        self.hud.setVisibility(0)
        self.hud.bringToFront()

    def paint_hud(self, reading):
        if self.hud is None or self.hud.getVisibility() != 0:
            return
        lines = [summary_line(reading), cpu_line(reading)]
        if self.check is not None:
            lines.append(self.check_line())
        self.hud.setText("\n".join(lines))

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
        self.check = {"steps": steps, "at": 0, "seen": 0, "sums": {}, "results": []}
        player.show_tab(PANEL_ACTIVE)
        self.update()
        self.switch_effect(None)
        _log("profiler: check of %d effects" % (len(steps) - 1))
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
            base = check["results"][0]
            results = []
            for flag, cpu, frame in check["results"][1:]:
                saved_ms = (base[2] - frame) if base[2] is not None and frame is not None else None
                results.append((flag, base[1] - cpu, saved_ms))
            results.sort(key=lambda item: -item[1])
            self.results = results
            _log("profiler: check: %s" % ", ".join("%s %.1f%%" % (flag[4:], cpu) for flag, cpu, _ in results))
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


def summary_line(reading):
    if reading.get("frame") is None:
        return tr("кадров нет: на экране ничего не меняется")
    return tr("%d к/с · кадр %.1f мс · рывки %d%%") % (round(reading.get("fps", 0)), reading["frame"],
                                                      round(reading.get("janky", 0)))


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

    ROWS = (("fps", "Кадров в секунду"), ("frame", "Время кадра"), ("janky", "Опоздавших кадров"),
            ("layout", "Раскладка"), ("draw", "Рисование"), ("gpu", "Отрисовка (RenderThread)"),
            ("cpu", "Процессор, всё приложение"), ("ui", "Главный поток"), ("render", "Поток отрисовки"),
            ("memory", "Память"))

    def __init__(self, owner):
        super().__init__(owner, tr("Нагрузка на телефон"))
        self.plugin = owner.plugin
        self.profiler = profiler(self.plugin)
        self.values = {}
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
        self.section(self.body, tr("Сейчас"))
        plate = self.card(self.body)
        for key, title in self.ROWS:
            _row, _title, value = self.item_row(plate, tr(title), "…")
            self.values[key] = value
        self.note(self.body, tr("У плавного экрана кадр короче %s мс. Процессор — в процентах одного ядра. Числа общие "
                                "для всего приложения: другие плагины тоже рисуют. Этот экран сам закрывает плеер — "
                                "плеер видно по плашке поверх него.") % "16,7")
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
                      tr("Плашка с числами сверху, пока открыт плеер. Нажатия проходят сквозь неё."), trailing=switch)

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
            for flag, cpu, ms in results:
                words = [tr("−%d%% процессора") % round(cpu) if cpu >= 0.5 else tr("почти ничего")]
                if ms is not None and ms >= 0.1:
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
        for key in ("frame", "layout", "draw", "gpu"):
            put(key, tr("%.1f мс") % reading[key] if reading.get(key) is not None else none)
        put("janky", "%d%%" % round(reading["janky"]) if reading.get("janky") is not None else none)
        for key in ("cpu", "ui", "render"):
            put(key, "%d%%" % round(reading[key]) if reading.get(key) is not None else none)
        if "heap" in reading:
            put("memory", tr("Java %d МБ, нативная %d МБ") % (round(reading["heap"]), round(reading.get("native", 0))))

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
