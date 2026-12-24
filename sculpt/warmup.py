# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""What the first opening of the player would load is loaded ahead, on a background thread a few seconds after the
start: the modules, the DEX classes, the sheet's own classes, Chaquopy's view of the widgets, the icons' paths. Nothing
is shown and nothing is kept but caches; a failed step costs nothing, the opening does it itself then."""

import threading
import time
from importlib import import_module

from android_utils import OnClickListener
from java import jclass

from .common import PANEL_TABS, SHEET, _ctx, _java_class, _log, run_on_work, sculpt_class, sculpt_method

WAIT = 4.0  # seconds after the start: Telegram's own start comes first
MODULES = ("icon_paths", "backdrop", "immersive", "landscape", "load_meter")  # what an opening imports, if nothing has yet
CLASSES = ("Backdrop", "Frame", "CanvasFx", "Bars", "Glass", "Fence", "SeekLine", "MiniViz", "LyricsFx", "Words",
           "VolumeLine", "TabLight", "PlayLook", "PlayHalo", "EdgeFade", "Behind", "Slide", "Queue", "QueueList", "Tilt", "Touch",
           "CoverTouch", "MiniTouch", "Pace", "Tint", "Glyph")
WIDGETS = ("android.widget.ImageView", "android.widget.TextView", "android.widget.FrameLayout", "android.view.View",
           "android.widget.LinearLayout")
OTHERS = ("android.graphics.drawable.GradientDrawable", "android.graphics.drawable.LayerDrawable",
          "android.graphics.drawable.InsetDrawable", "android.graphics.drawable.ShapeDrawable",
          "android.graphics.PorterDuffColorFilter", "android.graphics.PorterDuff$Mode", "android.view.Gravity",
          "android.text.TextUtils$TruncateAt", "android.widget.ImageView$ScaleType", "android.widget.FrameLayout$LayoutParams",
          "androidx.core.graphics.ColorUtils")


def start(plugin):
    threading.Thread(target=lambda: _run(plugin), name="succubus-warmup", daemon=True).start()


def _steps(plugin):
    from .icons import drawn
    for name in MODULES:
        yield lambda n=name: import_module("." + n, __package__)
    for name in CLASSES:
        yield lambda n=name: sculpt_class("sculpt." + n)
    yield lambda: sculpt_method("sculpt.SvgPath", "icon")
    for name in ("sculptLike", "sculptFullCover"):
        yield lambda n=name: run_on_work(lambda: None, n)  # the thread stands before the first song needs it
    sheet = SHEET
    loader = _ctx().getClassLoader()
    Class = jclass("java.lang.Class")
    seen = set()
    for field in _java_class(sheet).getDeclaredFields():
        name = str(field.getType().getName())
        if name in seen or not name.startswith(("com.exteragram.", "org.telegram.")):
            continue
        seen.add(name)
        yield lambda n=name: Class.forName(n, False, loader)
    for name in OTHERS:
        yield lambda n=name: jclass(n)
    for name in WIDGETS:
        yield lambda n=name: jclass(n)(_ctx()).setOnClickListener(OnClickListener(lambda view: None))
    for name in {icon for _, icons in PANEL_TABS for icon in icons}:
        yield lambda n=name: drawn(n)


def _run(plugin):
    time.sleep(WAIT)
    if plugin.player is not None or getattr(plugin, "unloaded", False):
        return  # opened already
    begun = time.monotonic()
    failed = []
    for step in _steps(plugin):
        if plugin.player is not None:
            return
        try:
            step()
        except Exception as e:
            failed.append(type(e).__name__)
        time.sleep(0.002)  # the UI thread's Python goes first
    _log("warmup: %d ms%s" % ((time.monotonic() - begun) * 1000, ", failed: %s" % failed if failed else ""))
