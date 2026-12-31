"""Stubs of the Android and Chaquopy side, enough to lay the player's page out on a computer (tests/run.py). They came
from Antigravity's own checks. The phone is still the judge: these only find what overlaps or falls off the page."""

import os
import sys
import types
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class FakeMethod:
    def __init__(self, name="fn"):
        self.name = name
        self.calls = []

    def invoke(self, target, *args):
        self.calls.append((target, args))
        return None

    def equals(self, other):
        return self is other


class FakeView:
    def __init__(self, *args, **kwargs):
        self.l = self.t = self.r = self.b = 0
        self.mw = self.mh = 0
        self.vis = 0
        self.alpha = 1.0
        self.tx = 0.0
        self.ty = 0.0
        self.enabled = True
        self.text = ""
        self.lp = types.SimpleNamespace(width=-1, height=-2, leftMargin=0, topMargin=0, rightMargin=0, bottomMargin=0,
                                         setMargins=lambda *a: None)
        self.children = []
        self.parent = None
        self.bg = None
        self.tag = None
        self.listener = None
        self.long_listener = None

    def measure(self, ws, hs):
        w = ws & ((1 << 30) - 1) if isinstance(ws, int) else 100
        h = hs & ((1 << 30) - 1) if isinstance(hs, int) else 40
        self.mw = w
        self.mh = h

    def layout(self, l, t, r, b):
        self.l, self.t, self.r, self.b = l, t, r, b

    def getLeft(self): return self.l
    def getTop(self): return self.t
    def getRight(self): return self.r
    def getBottom(self): return self.b
    def getMeasuredWidth(self): return self.mw
    def getMeasuredHeight(self): return self.mh
    def getWidth(self): return self.r - self.l
    def getHeight(self): return self.b - self.t
    def equals(self, other): return self is other
    def setVisibility(self, v): self.vis = v
    def getVisibility(self): return self.vis
    def setAlpha(self, a): self.alpha = float(a)
    def getAlpha(self): return self.alpha
    def setTranslationX(self, x): self.tx = float(x)
    def setTranslationY(self, y): self.ty = float(y)
    def getTranslationY(self): return self.ty
    def setEnabled(self, e): self.enabled = bool(e)
    def isEnabled(self): return self.enabled
    def setBackground(self, bg): self.bg = bg
    def getBackground(self): return self.bg
    def getLayoutParams(self): return self.lp
    def getLayoutDirection(self): return 0
    def setLayoutParams(self, lp): self.lp = lp
    def setContentDescription(self, d): self.desc = d
    def setText(self, s, *a): self.text = s
    def getText(self): return self.text
    def setTextSize(self, *a): pass
    def getPaint(self):
        metrics = types.SimpleNamespace(top=-21, ascent=-19, descent=5, bottom=6)
        return types.SimpleNamespace(measureText=lambda s: 100.0, getFontMetricsInt=lambda: metrics, getTextSize=lambda: 20.0)
    def setTypeface(self, *a): pass
    def setLetterSpacing(self, *a): pass
    def setAllCaps(self, *a): pass
    def setTextColor(self, *a): pass
    def setHint(self, *a): pass
    def setHintTextColor(self, *a): pass
    def setSingleLine(self, *a): pass
    def setEllipsize(self, *a): pass
    def setGravity(self, *a): pass
    def setPadding(self, *a): pass
    def setIncludeFontPadding(self, *a): pass
    def setScaleType(self, *a): pass
    def setImageResource(self, *a): pass
    def setImageDrawable(self, *a): pass
    def setColorFilter(self, *a): pass
    def setOnClickListener(self, l): self.listener = l
    def setOnLongClickListener(self, l): self.long_listener = l
    def setOnTouchListener(self, l): self.touch_listener = l
    def setTag(self, t): self.tag = t
    def getTag(self): return self.tag
    def invalidate(self): pass
    def requestLayout(self): pass
    def performClick(self):
        self.clicked = getattr(self, "clicked", 0) + 1
    def setOrientation(self, o): pass
    def addView(self, v, *a):
        v.parent = self
        self.children.append(v)
    def removeAllViews(self):
        self.children = []
    def removeView(self, v):
        if v in self.children:
            self.children.remove(v)
    def getChildCount(self): return len(self.children)
    def getChildAt(self, i): return self.children[i]
    def indexOfChild(self, v): return self.children.index(v) if v in self.children else -1
    def getParent(self): return self.parent
    def getDrawable(self): return None
    def setClipChildren(self, *a): pass
    def setClipToPadding(self, *a): pass
    def setClipBounds(self, *a): pass
    def animate(self): return MagicMock()
    def getTextView(self):
        tv = FakeView()
        tv.getPaint = lambda: types.SimpleNamespace(measureText=lambda s: 100.0)
        return tv
    def clearFocus(self): pass
    def getMinimumHeight(self): return 0
    def getPaddingLeft(self): return 0
    getPaddingRight = getPaddingTop = getPaddingBottom = getPaddingLeft
    def hashCode(self): return id(self) & 0x7fffffff
    def getContext(self): return MagicMock()
    def getPageOffset(self): return getattr(self, "_page_offset", 0.0)
    def getScrollX(self): return 0
    def post(self, run): return True
    def scrollTo(self, *a): pass
    def smoothScrollTo(self, *a): pass
    def __getattr__(self, name):
        if name.startswith(("set", "add", "remove", "clear", "bring")):
            return lambda *a, **kw: None
        raise AttributeError(name)


def install_mocks():
    # Minimal stubs for Android/Chaquopy runtime.
    java_mod = types.ModuleType("java")
    class JCls:
        def __init__(self, name): self._n = name
        def __call__(self, *a, **kw):
            if "LayoutParams" in self._n:
                return types.SimpleNamespace(width=a[0] if a else -1, height=a[1] if len(a) > 1 else -2,
                                             leftMargin=0, topMargin=0, rightMargin=0, bottomMargin=0,
                                             setMargins=lambda *x: None, setMarginStart=lambda *x: None, setMarginEnd=lambda *x: None, topMargin_val=0)
            if "View$MeasureSpec" in self._n:
                return self
            if any(k in self._n for k in ("GradientDrawable", "ShapeDrawable", "PathShape", "Path", "Paint")):
                return MagicMock()
            return FakeView()
        def __getattr__(self, k):
            if self._n == "android.view.View$MeasureSpec":
                if k == "EXACTLY": return 1 << 30
                if k == "AT_MOST": return 2 << 30
                if k == "makeMeasureSpec": return lambda s, m: (int(s) & ((1 << 30) - 1)) | m
            if self._n == "androidx.core.graphics.ColorUtils":
                if k == "setAlphaComponent": return lambda c, a: (int(c) & 0xFFFFFF) | (int(a) << 24)
            if self._n == "org.telegram.messenger.SharedConfig":
                return getattr(FakeSharedConfig, k)
            if self._n == "org.telegram.messenger.MediaController":
                return getattr(FakeMediaController, k)
            if self._n == "org.telegram.messenger.AndroidUtilities":
                return getattr(FakeAndroidUtils, k)
            return MagicMock()

    FakeAndroidUtils = types.SimpleNamespace(density=2.0, dp=lambda x: int(round(float(x) * 2.0)), bold=lambda: None, regular=lambda: None, hideKeyboard=lambda v: None)

    FakeSharedConfig = types.SimpleNamespace(shuffleMusic=False, repeatMode=0, setRepeatMode=lambda m: setattr(FakeSharedConfig, "repeatMode", m))
    FakeMediaController = types.SimpleNamespace(getInstance=lambda: types.SimpleNamespace(
        setPlaybackOrderType=lambda v: setattr(FakeSharedConfig, "shuffleMusic", v == 2)))

    class FakeInt:
        TYPE = "int"
        def __init__(self, v): self._v = int(v)
        def __int__(self): return self._v
    class FakeFloat:
        TYPE = "float"
        def __init__(self, v): self._v = float(v)
        def floatValue(self): return self._v
    class FakeBool:
        TYPE = "boolean"
        TRUE = True
        FALSE = False
        def __init__(self, v): self._v = bool(v)

    java_mod.jclass = lambda n: JCls(n)
    java_mod.jarray = lambda t: (lambda items: list(items))
    java_mod.jint = lambda x: int(x)
    java_mod.jbyte = lambda x: int(x)
    java_mod.jshort = lambda x: int(x)
    java_mod.jlong = lambda x: int(x)
    java_mod.jdouble = lambda x: float(x)
    java_mod.jboolean = lambda x: bool(x)
    java_mod.jfloat = lambda x: float(x)
    java_mod.dynamic_proxy = lambda *bases: object
    java_mod.cast = lambda cls, obj: obj
    sys.modules["java"] = java_mod
    lang_mod = types.ModuleType("java.lang")
    class FakeLong:
        TYPE = "long"
        def __init__(self, v): self._v = int(v)
        def __int__(self): return self._v

    lang_mod.Integer = FakeInt
    lang_mod.Long = FakeLong
    lang_mod.Float = FakeFloat
    lang_mod.Double = FakeFloat
    lang_mod.String = str
    lang_mod.Boolean = FakeBool
    lang_mod.Runnable = object
    lang_mod.String = str
    lang_mod.Object = object
    sys.modules["java.lang"] = lang_mod

    au = types.ModuleType("android_utils")
    au.OnClickListener = lambda fn: fn
    au.run_on_ui_thread = lambda fn, delay=0: fn() if delay == 0 else None
    au.copy_to_clipboard = lambda *a: None
    sys.modules["android_utils"] = au

    ui_mod = types.ModuleType("ui")
    sys.modules["ui"] = ui_mod
    bul = types.ModuleType("ui.bulletin")
    bul.BulletinHelper = MagicMock()
    sys.modules["ui.bulletin"] = bul
    settings = types.ModuleType("ui.settings")
    settings.__getattr__ = lambda name: MagicMock()
    sys.modules["ui.settings"] = settings

    bp = types.ModuleType("base_plugin")
    bp.BasePlugin = object
    bp.MethodHook = object
    bp.MenuItemData = bp.MenuItemType = MagicMock()
    sys.modules["base_plugin"] = bp

    fu = types.ModuleType("file_utils")
    fu.get_files_dir = lambda: ROOT
    sys.modules["file_utils"] = fu

    cu = types.ModuleType("client_utils")
    cu.get_last_fragment = lambda: None
    sys.modules["client_utils"] = cu
