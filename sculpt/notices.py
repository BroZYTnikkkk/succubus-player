# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Updates not looked at yet (BroNik 2026-12-11): a count over the Modules tab while a module has a newer version on
the server, and over Settings while a newer player is out. Opening the Modules tab, or Settings -> Updates for the
player (BroNik 2026-12-15: its row and a button down to it show the way), counts as looking; a still newer version
brings the count back. Found versions and seen ones are kept in the settings, so a restart keeps them."""

import json
import threading
import time

from android_utils import run_on_ui_thread

from .common import add_own_view, VERSION, _log

MODULES_FOUND = "modules_updates_found"  # {"module id": "version"} newer than installed, from the catalog
MODULES_SEEN = "modules_updates_seen"  # {"module id": "version"} the count was shown for and the tab opened
MODULES_CHECKED = "modules_checked_at"
PLAYER_FOUND = "update_found"  # the newest release of the chosen channel, newer than this player
PLAYER_SEEN = "update_seen"
CHECK_EVERY = 6 * 3600


def _dict(plugin, key):
    try:
        value = json.loads(plugin.get_setting(key, "") or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _put(plugin, key, value):
    plugin.set_setting(key, json.dumps(value, sort_keys=True))


def listeners(plugin):
    found = getattr(plugin, "notice_listeners", None)
    if found is None:
        found = plugin.notice_listeners = []
    return found


def changed(plugin):
    def tell():
        for listener in list(listeners(plugin)):
            try:
                listener()
            except Exception as e:
                plugin.report("update counts", e)
    run_on_ui_thread(tell)


# -- modules

def module_updates(plugin):
    """{id: version} of the found updates that are still newer than what is installed."""
    from .updater import newer
    host = getattr(plugin, "modules", None)
    if host is None:
        return {}
    have = {m["id"]: m.get("version") for m in host.installed()}
    return {module_id: version for module_id, version in _dict(plugin, MODULES_FOUND).items()
            if module_id in have and newer(version, have[module_id])}


def module_count(plugin):
    seen = _dict(plugin, MODULES_SEEN)
    return sum(1 for module_id, version in module_updates(plugin).items() if seen.get(module_id) != version)


def modules_found(plugin, entries):
    """The catalog was read: entries are its updates (host.updates())."""
    found = {e["id"]: str(e.get("version")) for e in entries}
    if found != _dict(plugin, MODULES_FOUND):
        _put(plugin, MODULES_FOUND, found)
        changed(plugin)


def modules_seen(plugin):
    if module_count(plugin):
        _put(plugin, MODULES_SEEN, dict(_dict(plugin, MODULES_SEEN), **module_updates(plugin)))
        changed(plugin)


def check_modules_at_start(plugin):
    """Twice a day at most, with the player's own check: the catalog read on a thread, its updates kept."""
    if not plugin.get_setting("update_auto", True) or getattr(plugin, "modules", None) is None:
        return
    try:
        last = int(plugin.get_setting(MODULES_CHECKED, 0))
    except (TypeError, ValueError):
        last = 0
    if time.time() - last < CHECK_EVERY:
        return

    def work():
        try:
            plugin.modules.read_catalog()  # tells modules_found itself
            plugin.set_setting(MODULES_CHECKED, int(time.time()))
        except Exception as e:
            _log("modules update check: %s" % e)

    threading.Thread(target=work, name="succubus-module-check", daemon=True).start()


# -- the player

def player_count(plugin):
    from .updater import newer, skipped
    version = str(plugin.get_setting(PLAYER_FOUND, "") or "")
    if not version or not newer(version, VERSION) or skipped(plugin, version):
        return 0
    return 0 if plugin.get_setting(PLAYER_SEEN, "") == version else 1


def player_found(plugin, version):
    """The updater's look found this version (or None: this player is the newest of its channel)."""
    version = str(version or "")
    if version != str(plugin.get_setting(PLAYER_FOUND, "") or ""):
        plugin.set_setting(PLAYER_FOUND, version)
        changed(plugin)


def player_seen(plugin):
    if player_count(plugin):
        plugin.set_setting(PLAYER_SEEN, str(plugin.get_setting(PLAYER_FOUND, "")))
        changed(plugin)


# -- Material 3 Expressive context-aware snackbar -----------------------------

SNACKBAR_DURATION_MS = 3000
SNACKBAR_ACTION_MS = 5000
SNACKBAR_RADIUS_DP = 16.0
SNACKBAR_MAX_W_DP = 420.0
SNACKBAR_GAP_DP = 12.0

_snack_proxies = {}


def _snack_run(fn):
    cls = _snack_proxies.get("run")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _SnackRun(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, action):
                super().__init__()
                self.fn = action

            def run(self):
                action = self.fn
                if action is not None:
                    action()

        cls = _snack_proxies["run"] = _SnackRun
    return cls(fn)


def _signed(argb):
    value = int(argb) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class _M3eSnackbar:
    """Context-aware M3E snackbar (16dp radius, on_surface bg, surface text, zero outlines)
    hosted directly in PlayerLayout via FrameLayout.LayoutParams and adapting to P-138,
    dock style, mini-player visibility, selection bar, and landscape orientation."""

    def __init__(self, player):
        self.player = player
        self.plugin = player.plugin
        self.box = None
        self.bg = None
        self.label = None
        self.action_btn = None
        self.shown = False
        self.disposed = False
        self._action = None
        self._handler = None
        self._hide_run = None
        self._gone_run = None
        self._color_key = None

    def _ensure_views(self):
        if self.box is not None or self.disposed:
            return self.box is not None
        player = self.player
        context = getattr(player, "context", None)
        layout = getattr(player, "layout", None)
        if context is None or layout is None:
            return False
        from android_utils import OnClickListener
        from java import jclass
        from .common import _dp

        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
        TextView = jclass("android.widget.TextView")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")

        bg = GradientDrawable()
        bg.setShape(0)
        bg.setStroke(0, 0)
        bg.setCornerRadius(float(_dp(SNACKBAR_RADIUS_DP)))

        box = LinearLayout(context)
        box.setOrientation(0)
        box.setGravity(16)
        box.setMinimumHeight(_dp(48))
        box.setPadding(_dp(16), _dp(12), _dp(16), _dp(12))
        box.setBackground(bg)
        box.setElevation(float(_dp(6)))
        box.setVisibility(4)  # INVISIBLE inside PlayerLayout, never 0x0
        box.setAlpha(0.0)
        box.setOnClickListener(OnClickListener(lambda _v: self.dismiss(False)))

        label = TextView(context)
        label.setTextSize(2, 14.0)
        label.setMaxLines(2)
        label.setEllipsize(TruncateAt.END)
        box.addView(label, Params(0, -2, 1.0))

        action_btn = TextView(context)
        action_btn.setTextSize(2, 14.0)
        action_btn.setSingleLine(True)
        try:
            action_btn.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        except Exception:
            action_btn.setTypeface(jclass("android.graphics.Typeface").DEFAULT_BOLD)
        action_btn.setPadding(_dp(12), _dp(4), _dp(4), _dp(4))
        action_btn.setVisibility(8)
        action_btn.setOnClickListener(OnClickListener(lambda _v: self._invoke_action()))
        act_lp = Params(-2, -2)
        act_lp.setMarginStart(_dp(4))
        box.addView(action_btn, act_lp)

        add_own_view(layout, box)
        box.setLayoutParams(FrameParams(-1, -2, 80))  # Gravity.BOTTOM

        self._handler = jclass("android.os.Handler")(jclass("android.os.Looper").getMainLooper())
        self._hide_run = _snack_run(lambda: self.dismiss(False))
        self._gone_run = _snack_run(self._finish_hide)
        self.box = box
        self.bg = bg
        self.label = label
        self.action_btn = action_btn
        return True

    def _invoke_action(self):
        cb = self._action
        self._action = None
        self.dismiss(False)
        if cb is not None:
            try:
                cb()
            except Exception as e:
                self.plugin.report("m3e snackbar action", e)

    def _finish_hide(self):
        if not self.shown and self.box is not None and not self.disposed:
            self.box.setVisibility(4)

    def _bottom_margin_px(self):
        from .common import _dp
        player = self.player
        nav = int(player.nav_bottom())
        if getattr(player, "cramped", False):
            return _dp(12)
        fold = getattr(player, "fold", None)
        p138_on_player = bool(fold is not None and fold.alone(player.active_tab))
        dock_hidden = bool(
            getattr(player, "panel_hidden", False)
            or (fold is not None and fold.whole())
            or getattr(player, "_m3e_immersive_hidden", False)
        )
        mini = getattr(player, "mini", None)
        mini_shown = bool(
            mini is not None
            and getattr(mini, "shown", False)
            and not getattr(mini, "immersive_hidden", False)
        )
        if mini_shown:
            lay_h = int(player.layout.getHeight() or 0)
            base_top = int(getattr(mini, "base_top", 0) or 0)
            if lay_h > 0 and base_top > 0:
                mini_top = int(round(base_top - float(getattr(mini, "offset", 0.0))))
                return max(nav + _dp(16), lay_h - mini_top + _dp(SNACKBAR_GAP_DP))
            try:
                return nav + _dp(mini._m3e_bottom_dp() + 60.0 + SNACKBAR_GAP_DP)
            except Exception:
                return nav + _dp(160)
        sel = getattr(player, "selection", None)
        if sel is not None and sel.active():
            sel_room = int(sel.room()) if hasattr(sel, "room") else _dp(64)
            dock_base = 0 if (player.landscape and player.dock_side != "bottom") or dock_hidden else int(player.panel_h)
            return nav + dock_base + sel_room + _dp(SNACKBAR_GAP_DP)
        if player.landscape:
            if player.dock_side != "bottom" or p138_on_player or dock_hidden:
                return nav + _dp(16)
            return nav + int(player.panel_h) + _dp(SNACKBAR_GAP_DP)
        if p138_on_player or dock_hidden:
            return nav + _dp(16)
        return nav + int(player.panel_h) + _dp(SNACKBAR_GAP_DP)

    def recolor(self, colors=None):
        if self.box is None or self.disposed:
            return
        from . import m3e
        if colors is None:
            try:
                colors = self.plugin.sheet_fields.get(self.player.sheet, "colors")
            except Exception:
                colors = None
        pal = m3e.tonal_palette(colors)
        bg_c = _signed(pal["on_surface"])
        fg_c = _signed(pal["surface"])
        act_c = _signed(m3e._ensure_contrast(pal["primary"], pal["on_surface"], min_ratio=4.5))
        key = (bg_c, fg_c, act_c)
        if key == self._color_key:
            return
        self._color_key = key
        self.bg.setStroke(0, 0)
        self.bg.setColor(bg_c)
        self.label.setTextColor(fg_c)
        self.action_btn.setTextColor(act_c)

    def reposition(self):
        if self.box is None or self.disposed:
            return
        from java import jclass
        from .common import _dp
        player = self.player
        lay = player.layout
        lay_w = int(lay.getWidth() or lay.getMeasuredWidth() or 0)
        lay_h = int(lay.getHeight() or lay.getMeasuredHeight() or 0)
        if lay_w <= 0 or lay_h <= 0:
            return
        content_left, content_width = player.content_span()
        if content_width <= 0:
            content_left, content_width = 0, lay_w
        side = _dp(16)
        avail = max(_dp(160), int(content_width) - 2 * side)
        if player.landscape:
            width = min(_dp(SNACKBAR_MAX_W_DP), avail)
            left = int(content_left) + (int(content_width) - width) // 2
        else:
            width = avail
            left = int(content_left) + side
        bottom_margin = self._bottom_margin_px()

        MeasureSpec = jclass("android.view.View$MeasureSpec")
        self.box.measure(
            MeasureSpec.makeMeasureSpec(max(1, int(width)), MeasureSpec.EXACTLY),
            MeasureSpec.makeMeasureSpec(max(1, lay_h), MeasureSpec.AT_MOST),
        )
        height = max(_dp(48), int(self.box.getMeasuredHeight()))
        top = max(_dp(8), lay_h - bottom_margin - height)

        FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
        lp = self.box.getLayoutParams()
        if lp is None or int(lp.width) != width or int(lp.height) != height or int(lp.leftMargin) != left or int(lp.topMargin) != top:
            new_lp = FrameParams(int(width), int(height), 51)  # TOP | LEFT
            new_lp.leftMargin = int(left)
            new_lp.topMargin = int(top)
            self.box.setLayoutParams(new_lp)
        self.box.layout(int(left), int(top), int(left + width), int(top + height))
        if self.shown:
            self.box.bringToFront()

    def show(self, text, action_label=None, action=None, duration_ms=None):
        if not self._ensure_views():
            return False
        from java import jclass
        from . import m3e
        from .common import _dp

        if self._handler is not None and self._hide_run is not None:
            self._handler.removeCallbacks(self._hide_run)
        self.label.setText(str(text or ""))
        self._action = action if action_label and action is not None else None
        if action_label and action is not None:
            self.action_btn.setText(str(action_label))
            self.action_btn.setVisibility(0)
        else:
            self.action_btn.setVisibility(8)

        self.recolor()
        self.shown = True
        self.reposition()

        box = self.box
        box.animate().cancel()
        box.setVisibility(0)
        box.bringToFront()
        cut = bool(getattr(getattr(self.plugin, "power", None), "cut_motion", False))
        springs_on = bool(m3e.get(self.plugin, "m3e_springs"))
        if cut:
            box.setAlpha(1.0)
            box.setTranslationY(0.0)
            box.setScaleX(1.0)
            box.setScaleY(1.0)
        else:
            box.setAlpha(0.0)
            box.setTranslationY(float(_dp(16)))
            box.setScaleX(0.96)
            box.setScaleY(0.96)
            interp = (
                jclass("android.view.animation.OvershootInterpolator")(1.15)
                if springs_on
                else jclass("android.view.animation.DecelerateInterpolator")(1.6)
            )
            box.animate().alpha(1.0).translationY(0.0).scaleX(1.0).scaleY(1.0) \
                .setDuration(200).setInterpolator(interp).start()

        ms = int(duration_ms if duration_ms is not None else (SNACKBAR_ACTION_MS if self._action is not None else SNACKBAR_DURATION_MS))
        if self._handler is not None and self._hide_run is not None and ms > 0:
            self._handler.postDelayed(self._hide_run, ms)
        return True

    def dismiss(self, immediate=False):
        if self._handler is not None and self._hide_run is not None:
            self._handler.removeCallbacks(self._hide_run)
        self.shown = False
        self._action = None
        box = self.box
        if box is None or self.disposed:
            return
        box.animate().cancel()
        cut = immediate or bool(getattr(getattr(self.plugin, "power", None), "cut_motion", False))
        if cut:
            box.setAlpha(0.0)
            box.setTranslationY(0.0)
            box.setVisibility(4)
        else:
            from java import jclass
            from .common import _dp
            interp = jclass("android.view.animation.DecelerateInterpolator")(1.5)
            anim = box.animate().alpha(0.0).translationY(float(_dp(10))).setDuration(160).setInterpolator(interp)
            if self._gone_run is not None:
                anim.withEndAction(self._gone_run)
            anim.start()

    def dispose(self):
        self.disposed = True
        self.shown = False
        self._action = None
        if self._handler is not None and self._hide_run is not None:
            try:
                self._handler.removeCallbacks(self._hide_run)
            except Exception:
                pass
        if self._hide_run is not None:
            self._hide_run.fn = None
            self._hide_run = None
        if self._gone_run is not None:
            self._gone_run.fn = None
            self._gone_run = None
        for view in (self.box, self.action_btn):
            if view is not None:
                try:
                    view.animate().cancel()
                    view.setOnClickListener(None)
                except Exception:
                    pass
        if self.box is not None:
            try:
                parent = self.box.getParent()
                if parent is not None:
                    parent.removeView(self.box)
            except Exception:
                pass
        self.box = None
        self.bg = None
        self.label = None
        self.action_btn = None


def snackbar_view(player):
    """Returns the M3E snackbar root view if attached to player (for Player.panel_views())."""
    ctrl = getattr(player, "_m3e_snackbar", None)
    return ctrl.box if ctrl is not None and not ctrl.disposed else None


def show_snackbar(player, text, action_label=None, action=None, duration_ms=None):
    """Shows the M3E context-aware snackbar over player when Material 3 Expressive is active.
    Returns True if displayed, False if M3E is inactive or player is unavailable."""
    if player is None:
        return False
    from . import m3e
    if not m3e.has(getattr(player, "plugin", None), "bar"):
        return False
    ctrl = getattr(player, "_m3e_snackbar", None)
    if ctrl is None or ctrl.disposed:
        ctrl = _M3eSnackbar(player)
        player._m3e_snackbar = ctrl
    try:
        return ctrl.show(text, action_label=action_label, action=action, duration_ms=duration_ms)
    except Exception as e:
        player.plugin.report("m3e snackbar", e)
        return False


def show_notice(plugin, text, animation="info", action_label=None, action=None, duration_ms=None):
    """Shows an M3E snackbar when M3E is active and the player sheet is open; falls back to
    exteraGram's Bulletin / BulletinHelper on all non-M3E designs."""
    player = getattr(plugin, "player", None) if plugin is not None else None
    if player is not None and show_snackbar(player, text, action_label=action_label, action=action, duration_ms=duration_ms):
        return True
    if plugin is not None and player is not None and getattr(player, "sheet", None) is not None:
        if action_label and action is not None:
            plugin.bulletin_button(player.sheet, animation, text, action_label, action, duration_ms)
        else:
            plugin.bulletin(player.sheet, animation, text)
        return True
    try:
        from ui.bulletin import BulletinHelper
        if action_label and action is not None:
            from .send_chat import _raw
            BulletinHelper.show_with_button(str(text), _raw("info", "error"), action_label, on_click=action,
                                            duration=int(duration_ms or BulletinHelper.DURATION_PROLONG))
        else:
            BulletinHelper.show_info(str(text))
    except Exception:
        pass
    return False


def reposition_snackbar(player):
    """Updates M3E snackbar position after layout, dock, mini-player, P-138, or orientation changes."""
    ctrl = getattr(player, "_m3e_snackbar", None)
    if ctrl is not None and not ctrl.disposed and ctrl.box is not None:
        try:
            ctrl.reposition()
        except Exception:
            pass


def recolor_snackbar(player, colors=None):
    """Updates M3E snackbar colors from the current cover-derived palette."""
    ctrl = getattr(player, "_m3e_snackbar", None)
    if ctrl is not None and not ctrl.disposed and ctrl.box is not None:
        try:
            ctrl.recolor(colors)
        except Exception:
            pass


def dismiss_snackbar(player, immediate=False):
    """Dismisses an active M3E snackbar on player."""
    ctrl = getattr(player, "_m3e_snackbar", None)
    if ctrl is not None and not ctrl.disposed:
        ctrl.dismiss(immediate=immediate)


def dispose_snackbar(player):
    """Releases and detaches the M3E snackbar from player (called on dispose or leaving M3E)."""
    ctrl = getattr(player, "_m3e_snackbar", None)
    if ctrl is not None:
        ctrl.dispose()
        player._m3e_snackbar = None
