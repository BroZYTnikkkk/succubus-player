# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Power saving (ROADMAP P-20): cuts heavy visual effects on low battery or when Telegram's own power saving is on.

Battery changes come from one Android BroadcastReceiver in sculpt.PowerWatch (no per-frame reads). Every effect checks
a single boolean flag on plugin.power (graphics.FLAGS: cut_vis, cut_glow, ...) and turns off through the same path its
own setting uses; when power saving ends, effects return automatically. The flags also carry the graphics level
(graphics.py, P-112): refresh() merges the level's cuts with power saving's."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass

from . import graphics
from .common import _ctx, _log, sculpt_method
from .i18n import tr

MODE_OFF = 0
MODE_TELEGRAM = 1
MODE_THRESHOLD = 2

DEFAULT_THRESHOLD = 20  # percent; 100 means always on (like Telegram's slider)
MODES = ("Выключено", "Как в Telegram", "Свой порог")

# (setting key, PowerSaver flag name, title key, hint key)
EFFECTS = (
    ("power_cut_vis", "cut_vis", "Визуализатор", "Столбики в плеере и мини-плеере, ритм полоски."),
    ("power_cut_glow", "cut_glow", "Свечение", "Фон в такт музыке и ореол кнопки плея."),
    ("power_cut_particles", "cut_particles", "Частицы", "Частицы на фоне плеера."),
    ("power_cut_blur", "cut_blur", "Размытие и стекло",
     "Размытая обложка на фоне, живое стекло, размытие текста и видео."),
    ("power_cut_canvas", "cut_canvas", "Видео Canvas", "Видео Spotify и Яндекс Музыки вместо обложки."),
)

_blur_cut = False  # read by sheets.blur_allowed(), which has no plugin reference
_runnable_cls = None
_callback_cls = None


def blur_cut():
    """Cheap module-level flag for dialogs/sheets (sculpt/sheets.py) that have no plugin reference."""
    return _blur_cut


def _make_runnable(action):
    global _runnable_cls
    if _runnable_cls is None:
        class _Run(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, fn):
                super().__init__()
                self.fn = fn

            def run(self):
                fn = self.fn
                if fn is not None:
                    fn()
        _runnable_cls = _Run
    return _runnable_cls(action)


def _make_callback(action):
    global _callback_cls
    if _callback_cls is None:
        class _Cb(dynamic_proxy(jclass("org.telegram.messenger.Utilities$Callback"))):
            def __init__(self, fn):
                super().__init__()
                self.fn = fn

            def run(self, value):
                fn = self.fn
                if fn is not None:
                    fn(value)
        _callback_cls = _Cb
    return _callback_cls(action)


class PowerSaver:
    def __init__(self, plugin):
        self.plugin = plugin
        self.saving = False
        self.cut_vis = False
        self.cut_glow = False
        self.cut_particles = False
        self.cut_blur = False
        self.cut_canvas = False
        self.cut_motion = False
        self.cut_beats = False
        self.cut_tab_glow = False
        self.level = graphics.HIGH  # the graphics level in force, power saving counted
        self.percent = -1
        self.charging = False
        self.system_save = False
        self._watch = None
        self._watch_active = False
        self._lite_cb = None
        self._lite_applied = None  # True / False once we know whether LiteMode.isPowerSaverApplied exists
        self._stopped = False

    def mode(self):
        try:
            value = int(self.plugin.get_setting("power_mode", MODE_OFF))
        except Exception:
            return MODE_OFF
        return value if value in (MODE_OFF, MODE_TELEGRAM, MODE_THRESHOLD) else MODE_OFF

    def threshold(self):
        try:
            value = int(self.plugin.get_setting("power_threshold", DEFAULT_THRESHOLD))
        except Exception:
            return DEFAULT_THRESHOLD
        return max(5, min(100, value))

    def start(self):
        self._stopped = False
        self._start_watch()
        self._start_lite_listener()
        self.refresh(notify=False)

    def stop(self):
        global _blur_cut
        self._stopped = True
        if self._watch is not None:
            self._watch.fn = None
            self._watch = None
        if self._watch_active:
            self._watch_active = False
            try:
                stop = sculpt_method("sculpt.PowerWatch", "stop")
                if stop is not None:
                    stop.invoke(None, _ctx())
            except Exception as e:
                _log("power stop: %s" % e)
        if self._lite_cb is not None:
            cb, self._lite_cb = self._lite_cb, None
            cb.fn = None
            try:
                lite = jclass("org.telegram.messenger.LiteMode")
                lite.removeOnPowerSaverAppliedListener(cb)
            except Exception:
                pass
        self.saving = False
        for flag in graphics.FLAGS:
            setattr(self, flag, False)
        self.level = graphics.HIGH
        _blur_cut = False

    def _start_watch(self):
        start = sculpt_method("sculpt.PowerWatch", "start")
        if start is None:
            _log("power: sculpt.PowerWatch missing, falling back to sticky battery reads")
            return
        try:
            self._watch = _make_runnable(self._on_battery)
            start.invoke(None, _ctx(), self._watch)
            self._watch_active = True
        except Exception as e:
            self._watch = None
            self._watch_active = False
            _log("power watch: %s" % e)

    def _start_lite_listener(self):
        """Follows Telegram's own Power Saving slider changes live when the client exposes the listener."""
        try:
            lite = jclass("org.telegram.messenger.LiteMode")
            cb = _make_callback(self._on_lite)
            lite.addOnPowerSaverAppliedListener(cb)
            self._lite_cb = cb
        except Exception as e:
            self._lite_cb = None
            _log("power: LiteMode listener unavailable (%s)" % type(e).__name__)

    def _on_battery(self):
        if self._stopped:
            return
        run_on_ui_thread(self._battery_tick)

    def _battery_tick(self):
        if self._stopped:
            return
        self.refresh(notify=True)
        if self.mode() == MODE_TELEGRAM:
            # Telegram's own receiver listens to the same broadcast; recheck briefly after it processes it
            run_on_ui_thread(lambda: not self._stopped and self.refresh(notify=True), 150)

    def _on_lite(self, _applied):
        if self._stopped:
            return
        run_on_ui_thread(lambda: not self._stopped and self.refresh(notify=True))

    def _read_battery(self):
        if self._watch_active:
            try:
                self.percent = int(sculpt_method("sculpt.PowerWatch", "percent").invoke(None))
                self.charging = bool(sculpt_method("sculpt.PowerWatch", "charging").invoke(None))
                self.system_save = bool(sculpt_method("sculpt.PowerWatch", "systemSave").invoke(None))
                return
            except Exception as e:
                _log("power read: %s" % e)
        try:
            ctx = _ctx()
            intent = ctx.registerReceiver(None, jclass("android.content.IntentFilter")("android.intent.action.BATTERY_CHANGED"))
            if intent is not None:
                level = int(intent.getIntExtra("level", -1))
                scale = int(intent.getIntExtra("scale", 100))
                if level >= 0 and scale > 0:
                    self.percent = max(0, min(100, int(round(level * 100.0 / scale))))
                status = int(intent.getIntExtra("status", -1))
                plugged = int(intent.getIntExtra("plugged", 0))
                self.charging = plugged != 0 or status in (2, 5)  # CHARGING, FULL
        except Exception:
            pass

    def _telegram_saving(self):
        """True when Telegram's own LiteMode power saving is currently applied."""
        try:
            lite = jclass("org.telegram.messenger.LiteMode")
        except Exception:
            return False
        if self._lite_applied is not False:
            try:
                applied = bool(lite.isPowerSaverApplied())
                self._lite_applied = True
                return applied
            except Exception as e:
                self._lite_applied = False
                _log("power: LiteMode.isPowerSaverApplied unavailable (%s), checking flags" % type(e).__name__)
        # fallback using the three flags confirmed in exteraGram source (MusicPlayerSheet.java, AlertDialog.java)
        try:
            return not (bool(lite.isEnabled(lite.FLAG_CHAT_BACKGROUND))
                        and bool(lite.isEnabled(lite.FLAG_PARTICLES))
                        and bool(lite.isEnabled(lite.FLAG_CHAT_BLUR)))
        except Exception:
            return False

    def refresh(self, notify=True):
        """Recomputes saving and the five cheap per-effect flags; applies changes to the open player when notify=True."""
        global _blur_cut
        self._read_battery()
        mode = self.mode()
        if mode == MODE_OFF:
            saving = False
        elif mode == MODE_TELEGRAM:
            saving = self._telegram_saving()
        else:
            limit = self.threshold()
            saving = True if limit >= 100 else (not self.charging and 0 <= self.percent <= limit)

        current, cuts = graphics.effective(self.plugin, saving)
        before = (self.saving, self.level) + tuple(getattr(self, flag) for flag in graphics.FLAGS)
        after = (saving, current) + tuple(flag in cuts for flag in graphics.FLAGS)
        self.saving, self.level = saving, current
        for flag in graphics.FLAGS:
            setattr(self, flag, flag in cuts)
        _blur_cut = self.cut_blur
        graphics.apply_java(current)
        if after == before:
            return False
        _log("power: saving=%s level=%d cuts=%s (mode=%d, battery=%d%%, charging=%s)"
             % (self.saving, current, ",".join(flag[4:] for flag in graphics.FLAGS if flag in cuts) or "-",
                mode, self.percent, self.charging))
        if notify:
            at = 2 + graphics.FLAGS.index("cut_canvas")
            canvas_changed = before[at] != after[at]
            self.plugin.power_changed(canvas_changed)
        return True

    def badge(self):
        """Short status label for the main Settings screen row."""
        mode = self.mode()
        if self.saving:
            return tr("Активно")
        if mode == MODE_TELEGRAM:
            return tr("Как в Telegram")
        if mode == MODE_THRESHOLD:
            limit = self.threshold()
            return tr("Всегда") if limit >= 100 else "< %d%%" % limit
        return ""

    def status_line(self):
        """One-line live status for the top of the Power Saving settings screen."""
        mode = self.mode()
        if mode == MODE_OFF:
            head = tr("Сейчас: выключено")
        elif self.saving:
            head = tr("Сейчас: активно")
        else:
            head = tr("Сейчас: неактивно")
        if self.percent < 0:
            return head
        if self.charging:
            return "%s (%s)" % (head, tr("заряд %d%%, зарядка") % self.percent)
        return "%s (%s)" % (head, tr("заряд %d%%") % self.percent)
