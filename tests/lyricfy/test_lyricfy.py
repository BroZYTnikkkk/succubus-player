"""Full automated test suite for the LyricFy module (modules/lyricfy/).

Runs:
  1. Pure JVM EngineTests.java (Spring, LyricsConfig, Predict) via SCULPT_JDK / javac / java
  2. Python <-> Java contract checks (Pane.SIGNATURES, Pane.fit, Backdrop.SIGNATURES, 64 P_* & FX_DEFAULTS)
  3. Static hygiene checks on modules/lyricfy/java/src/lyricfy/*.java
  4. Python unit tests for lyricfy_py (model, voices, cache, choices, text, search, tokens, words)
  5. Diagnostic ring buffer & py_compile across every .py file in modules/lyricfy/
"""

import ast
import base64
import collections
import glob
import importlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LYRICFY_DIR = os.path.join(ROOT, "modules", "lyricfy")
JAVA_SRC_DIR = os.path.join(LYRICFY_DIR, "java", "src", "lyricfy")
TEST_DIR = os.path.dirname(os.path.abspath(__file__))

if LYRICFY_DIR not in sys.path:
    sys.path.insert(0, LYRICFY_DIR)

from lyricfy_py import cache as cache_mod, choices as choices_mod, model, search, settings, text, tokens, voices, words


# -- Helpers for Java source parsing & JDK discovery

def _find_jdk_bin(tool):
    jdk = os.environ.get("SCULPT_JDK", r"C:\apktools\jdk21-extract\jdk-21.0.13+9")
    for ext in (".exe", ""):
        cand = os.path.join(jdk, "bin", tool + ext)
        if os.path.isfile(cand):
            return cand
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError("Could not locate %s (set SCULPT_JDK or add to PATH)" % tool)


def _strip_java_comments(src):
    """Removes // and /* ... */ comments while preserving line structure."""
    pattern = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.DOTALL)

    def repl(m):
        tok = m.group(0)
        if tok.startswith(("//", "/*")):
            return re.sub(r"[^\n]", " ", tok)
        return tok

    return pattern.sub(repl, src)


def _parse_java_imports(src):
    mapping = {}
    for m in re.finditer(r"^\s*import\s+([\w.]+)\.(\w+)\s*;", src, re.MULTILINE):
        mapping[m.group(2)] = "%s.%s" % (m.group(1), m.group(2))
    return mapping


def _normalize_java_type(raw_type, imports):
    t = raw_type.strip()
    is_array = t.endswith("[]")
    base = t[:-2].strip() if is_array else t
    primitives = {"boolean", "byte", "short", "int", "long", "float", "double", "char"}
    java_lang = {"Object", "String", "CharSequence", "Integer", "Float", "Boolean"}
    if base in primitives:
        fqcn = base
    elif base in imports:
        fqcn = imports[base]
    elif base in java_lang:
        fqcn = "java.lang." + base
    else:
        fqcn = base
    return fqcn + ("[]" if is_array else "")


def _extract_public_static_methods(java_path):
    with open(java_path, "r", encoding="utf-8") as f:
        raw = f.read()
    clean = _strip_java_comments(raw)
    imports = _parse_java_imports(clean)
    methods = {}
    sig_re = re.compile(r"public\s+static\s+[\w<>\[\].]+\s+(\w+)\s*\(([^)]*)\)")
    for m in sig_re.finditer(clean):
        name = m.group(1)
        params_raw = m.group(2).strip()
        if not params_raw:
            params = ()
        else:
            params = []
            for part in params_raw.split(","):
                tokens_p = [tok for tok in part.strip().split() if tok != "final"]
                params.append(_normalize_java_type(" ".join(tokens_p[:-1]), imports))
            params = tuple(params)
        methods[name] = params
    return methods


def _extract_succubus_signatures(class_name):
    succubus_path = os.path.join(LYRICFY_DIR, "succubus.py")
    with open(succubus_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=succubus_path)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.Assign):
                    for target in item.targets:
                        if isinstance(target, ast.Name) and target.id == "SIGNATURES":
                            return ast.literal_eval(item.value)
    raise AssertionError("SIGNATURES not found in class %s" % class_name)


def _extract_java_methods_with_bodies(clean_src):
    """Yields (method_name, body_text) for methods inside a Java file."""
    # Match method declarations inside class body (skip constructors/control flow)
    hdr_re = re.compile(
        r"(?:(?:public|private|protected|static|final|synchronized|override)\s+)*"
        r"[\w<>\[\].]+\s+(\w+)\s*\([^;{]*\)\s*(?:throws\s+[\w.,\s]+)?\{"
    )
    skip_names = {"if", "for", "while", "switch", "catch", "synchronized"}
    pos = 0
    while True:
        m = hdr_re.search(clean_src, pos)
        if not m:
            break
        name = m.group(1)
        brace_start = m.end() - 1
        if name in skip_names:
            pos = m.end()
            continue
        depth = 0
        i = brace_start
        n = len(clean_src)
        while i < n:
            ch = clean_src[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    yield name, clean_src[brace_start:i + 1]
                    pos = i + 1
                    break
            i += 1
        else:
            break


# -- 1. Pure JVM EngineTests.java runner

class TestJavaEngine(unittest.TestCase):
    def test_engine_tests_java(self):
        javac = _find_jdk_bin("javac")
        java = _find_jdk_bin("java")
        sources = [
            os.path.join(JAVA_SRC_DIR, "Spring.java"),
            os.path.join(JAVA_SRC_DIR, "LyricsMath.java"),
            os.path.join(JAVA_SRC_DIR, "LyricsConfig.java"),
            os.path.join(JAVA_SRC_DIR, "Predict.java"),
            os.path.join(TEST_DIR, "EngineTests.java"),
        ]
        with tempfile.TemporaryDirectory(prefix="lyricfy_jvm_test_") as work:
            comp = subprocess.run(
                [javac, "--release", "11", "-d", work] + sources,
                capture_output=True, text=True
            )
            self.assertEqual(comp.returncode, 0, "javac failed:\n%s\n%s" % (comp.stdout, comp.stderr))
            run = subprocess.run(
                [java, "-cp", work, "lyricfy.EngineTests"],
                capture_output=True, text=True
            )
            self.assertEqual(run.returncode, 0, "EngineTests failed:\n%s\n%s" % (run.stdout, run.stderr))
            self.assertIn("EngineTests OK", run.stdout)


# -- 2. Python <-> Java contracts

class TestContracts(unittest.TestCase):
    def test_pane_signatures_match(self):
        py_sigs = _extract_succubus_signatures("Pane")
        java_sigs = _extract_public_static_methods(os.path.join(JAVA_SRC_DIR, "Pane.java"))
        self.assertEqual(set(py_sigs.keys()), set(java_sigs.keys()),
                         "Pane.SIGNATURES keys mismatch Pane.java public static methods")
        for name, expected in py_sigs.items():
            exp = tuple(expected)
            got = java_sigs[name]
            # Accept Typeface[] in either JVM/descriptor form from source parsing.
            norm = lambda t: (t.replace("[Landroid.graphics.Typeface;", "android.graphics.Typeface[]").replace("[Ljava.lang.String;", "java.lang.String[]")
                             if isinstance(t, str) else t)
            self.assertEqual(tuple(norm(x) for x in got), tuple(norm(x) for x in exp),
                             "Signature mismatch for Pane.%s" % name)

    def test_pane_fit_method(self):
        with open(os.path.join(JAVA_SRC_DIR, "Pane.java"), "r", encoding="utf-8") as f:
            clean = _strip_java_comments(f.read())
        m = re.search(r"public\s+void\s+fit\s*\(\s*float\s+\w+\s*,\s*boolean\s+\w+\s*,\s*int\s+\w+\s*,\s*int\s+\w+\s*\)", clean)
        self.assertIsNotNone(m, "Pane.java must declare public void fit(float, boolean, int, int)")

    def test_backdrop_signatures_match(self):
        py_sigs = _extract_succubus_signatures("Backdrop")
        java_sigs = _extract_public_static_methods(os.path.join(JAVA_SRC_DIR, "BackdropView.java"))
        self.assertEqual(set(py_sigs.keys()), set(java_sigs.keys()),
                         "Backdrop.SIGNATURES keys mismatch BackdropView.java public static methods")
        for name, expected in py_sigs.items():
            self.assertEqual(java_sigs[name], tuple(expected),
                             "Signature mismatch for BackdropView.%s" % name)

    def test_fx_indices_and_defaults_match(self):
        # settings.py P_* indices
        py_consts = {k: getattr(settings, k) for k in dir(settings) if k.startswith("P_")}
        self.assertEqual(len(py_consts), 64, "settings.py must define 64 P_* constants")
        self.assertEqual(len(settings.FX_DEFAULTS), 64, "settings.FX_DEFAULTS must have 64 elements")
        self.assertEqual(set(py_consts.values()), set(range(64)), "settings.py P_* must cover 0..63")

        # LyricsConfig.java P_* indices & DEFAULTS
        with open(os.path.join(JAVA_SRC_DIR, "LyricsConfig.java"), "r", encoding="utf-8") as f:
            cfg_clean = _strip_java_comments(f.read())
        cfg_consts = {m.group(1): int(m.group(2))
                      for m in re.finditer(r"public\s+static\s+final\s+int\s+(P_\w+)\s*=\s*(\d+)\s*;", cfg_clean)}
        self.assertEqual(cfg_consts, py_consts, "LyricsConfig.java P_* indices must match settings.py")
        m_count = re.search(r"public\s+static\s+final\s+int\s+COUNT\s*=\s*(\d+)\s*;", cfg_clean)
        self.assertIsNotNone(m_count)
        self.assertEqual(int(m_count.group(1)), 64)

        m_def = re.search(r"public\s+static\s+final\s+float\[\]\s+DEFAULTS\s*=\s*\{([^}]+)\}\s*;", cfg_clean, re.DOTALL)
        self.assertIsNotNone(m_def)
        java_defaults = [float(x.strip().rstrip("fF")) for x in m_def.group(1).split(",") if x.strip()]
        self.assertEqual(len(java_defaults), 64, "LyricsConfig.DEFAULTS must have 64 entries")
        for idx, (py_v, j_v) in enumerate(zip(settings.FX_DEFAULTS, java_defaults)):
            self.assertAlmostEqual(float(py_v), j_v, places=5, msg="FX_DEFAULTS mismatch at index %d" % idx)

        # Pane.java re-exported P_* constants
        with open(os.path.join(JAVA_SRC_DIR, "Pane.java"), "r", encoding="utf-8") as f:
            pane_clean = _strip_java_comments(f.read())
        pane_consts = {m.group(1): m.group(2)
                       for m in re.finditer(r"public\s+static\s+final\s+int\s+(P_\w+)\s*=\s*LyricsConfig\.(P_\w+)\s*;", pane_clean)}
        self.assertEqual(set(pane_consts.keys()), set(py_consts.keys()), "Pane.java must re-export all 64 P_* constants")
        for k, target in pane_consts.items():
            self.assertEqual(k, target, "Pane.%s must map to LyricsConfig.%s" % (k, k))


# -- 3. Static hygiene checks on all Java sources

class TestJavaHygiene(unittest.TestCase):
    def _java_files(self):
        files = sorted(glob.glob(os.path.join(JAVA_SRC_DIR, "*.java")))
        self.assertTrue(len(files) >= 6, "Expected LyricFy Java source files")
        return files

    def test_no_bitmap_recycle(self):
        for path in self._java_files():
            with open(path, "r", encoding="utf-8") as f:
                clean = _strip_java_comments(f.read())
            for lineno, line in enumerate(clean.splitlines(), 1):
                if ".recycle(" in line:
                    # Only VelocityTracker.recycle() is allowed
                    self.assertRegex(
                        line, r"\btracker\.recycle\s*\(",
                        "Disallowed .recycle() in %s:%d: %s" % (os.path.basename(path), lineno, line.strip()),
                    )

    def test_no_linear_gradient_in_draw(self):
        for path in self._java_files():
            with open(path, "r", encoding="utf-8") as f:
                clean = _strip_java_comments(f.read())
            for name, body in _extract_java_methods_with_bodies(clean):
                if name == "onDraw" or name.startswith("draw"):
                    self.assertNotIn(
                        "new LinearGradient", body,
                        "Per-frame new LinearGradient found in %s.%s()" % (os.path.basename(path), name),
                    )

    def test_no_new_text_paint_in_methods(self):
        for path in self._java_files():
            with open(path, "r", encoding="utf-8") as f:
                clean = _strip_java_comments(f.read())
            for name, body in _extract_java_methods_with_bodies(clean):
                self.assertNotIn(
                    "new TextPaint", body,
                    "new TextPaint found inside method %s.%s()" % (os.path.basename(path), name),
                )

    def test_request_disallow_intercept_null_guarded(self):
        for path in self._java_files():
            with open(path, "r", encoding="utf-8") as f:
                clean = _strip_java_comments(f.read())
            lines = clean.splitlines()
            for idx, line in enumerate(lines):
                if "requestDisallowInterceptTouchEvent" in line:
                    context = "\n".join(lines[max(0, idx - 4):idx + 1])
                    self.assertRegex(
                        context, r"if\s*\(\s*\w+\s*!=\s*null\s*\)",
                        "Unguarded requestDisallowInterceptTouchEvent in %s:%d" % (os.path.basename(path), idx + 1),
                    )

    def test_no_clip_rect_or_shadow_layer_in_renderer(self):
        path = os.path.join(JAVA_SRC_DIR, "LyricsRenderer.java")
        with open(path, "r", encoding="utf-8") as f:
            clean = _strip_java_comments(f.read())
        self.assertNotIn("clipRect(", clean)
        self.assertNotIn("clipOutRect(", clean)
        self.assertNotIn("setShadowLayer(", clean)

    def test_no_legacy_wordbox(self):
        for path in self._java_files():
            with open(path, "r", encoding="utf-8") as f:
                clean = _strip_java_comments(f.read())
            self.assertNotIn("WordBox", clean, "Legacy WordBox found in %s" % os.path.basename(path))

    def test_lyrics_math_pure_java(self):
        path = os.path.join(JAVA_SRC_DIR, "LyricsMath.java")
        with open(path, "r", encoding="utf-8") as f:
            clean = _strip_java_comments(f.read())
        self.assertNotRegex(clean, r"(?m)^\s*import\s+android\.", "LyricsMath.java must not import android.*")

    def test_backdrop_view_hygiene(self):
        path = os.path.join(JAVA_SRC_DIR, "BackdropView.java")
        with open(path, "r", encoding="utf-8") as f:
            clean = _strip_java_comments(f.read())
        self.assertNotIn(".recycle(", clean, "BackdropView.java must not call .recycle()")
        for name, body in _extract_java_methods_with_bodies(clean):
            if name == "onDraw" or name.startswith("draw"):
                self.assertNotIn("new LinearGradient", body,
                                 "BackdropView.%s() must not allocate LinearGradient in draw path" % name)
            self.assertNotIn("new TextPaint", body,
                             "BackdropView.%s() must not allocate TextPaint" % name)
        # SIGNATURES contract must match exactly (guarded here too for explicit hygiene)
        py_sigs = _extract_succubus_signatures("Backdrop")
        java_sigs = _extract_public_static_methods(path)
        self.assertEqual(py_sigs, java_sigs, "Backdrop.SIGNATURES must match BackdropView.java exactly")

    def test_liga_disabled_on_timed_text(self):
        renderer_path = os.path.join(JAVA_SRC_DIR, "LyricsRenderer.java")
        layout_path = os.path.join(JAVA_SRC_DIR, "LyricsLayout.java")
        with open(renderer_path, "r", encoding="utf-8") as f:
            renderer = _strip_java_comments(f.read())
        with open(layout_path, "r", encoding="utf-8") as f:
            layout = _strip_java_comments(f.read())
        # Renderer must apply the no-ligature feature setting during timed glyph drawing.
        self.assertRegex(renderer, r"setFontFeatureSettings\s*\(.*NO_LIGATURES",
                         "LyricsRenderer.java must disable ligatures (setFontFeatureSettings NO_LIGATURES)")
        self.assertIn("paint.setFontFeatureSettings(null)", renderer,
                      "LyricsRenderer.java must restore font feature settings")
        # Layout must define and use the liga-0 feature string for timed text shaping.
        self.assertRegex(layout, r"NO_LIGATURES\s*=\s*\"'liga'\s*0",
                         "LyricsLayout.java must define NO_LIGATURES with 'liga' 0")
        self.assertRegex(layout, r"setFontFeatureSettings\s*\(\s*complexOrRtl\s*\?\s*null\s*:\s*NO_LIGATURES\s*\)",
                         "LyricsLayout.java must apply NO_LIGATURES for non-complex timed text")

    def test_no_syllable_wrap_break(self):
        layout_path = os.path.join(JAVA_SRC_DIR, "LyricsLayout.java")
        with open(layout_path, "r", encoding="utf-8") as f:
            clean = _strip_java_comments(f.read())
        # A syllable-start boundary must not be marked as a legal wrap break.
        self.assertNotRegex(
            clean,
            r"canBreak\s*\[[^\]]+\]\s*=\s*true\s*;[^\n]*\b(?:a\s*==\s*from\s*\[\s*wi\s*\]|from\s*\[\s*wi\s*\]\s*==\s*a\b)",
            "LyricsLayout.java must not mark syllable start (a == from[wi]) as canBreak",
        )
        self.assertNotIn("a == from[wi]", clean,
                         "LyricsLayout.java must not use syllable-start wrap break condition a == from[wi]")


# -- 4. Python unit tests for lyricfy_py

class TestModel(unittest.TestCase):
    def test_lrc_and_enhanced_word_lrc(self):
        lrc = "[ti:Test]\n[00:01.00]First line\n[00:05.00]Second line\n[00:08.50]\n"
        song = model.parse_lrc(lrc, source="LRCLIB")
        self.assertIsNotNone(song)
        self.assertTrue(song.synced)
        self.assertFalse(song.words)
        self.assertEqual(len(song.lines), 2)
        self.assertAlmostEqual(song.lines[0].time, 1.0)
        self.assertAlmostEqual(song.lines[1].end, 8.5)

        enhanced = "[00:01.00]<00:01.00>Hello <00:01.50>world<00:02.10>\n[00:03.00]<00:03.00>Again<00:03.80>\n"
        wsong = model.parse_lrc(enhanced, source="Test")
        self.assertTrue(wsong.words)
        self.assertEqual(wsong.lines[0].text, "Hello world")
        self.assertEqual(len(wsong.lines[0].words), 2)
        self.assertAlmostEqual(wsong.lines[0].words[0][0], 1.0)
        self.assertAlmostEqual(wsong.lines[0].words[1][1], 2.1)

        # Round-trip Enhanced LRC
        exported = model.to_lrc(wsong, words=True)
        reparsed = model.parse_lrc(exported)
        self.assertTrue(reparsed.words)
        self.assertEqual(reparsed.lines[0].text, "Hello world")

    def test_ttml_voices_bg_group_roundtrip(self):
        ttml = """<?xml version="1.0" encoding="utf-8"?>
<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttm="http://www.w3.org/ns/ttml#metadata"
    xmlns:itunes="http://music.apple.com/lyric-ttml-extensions" itunes:timing="Word">
  <head><metadata>
    <ttm:title>Duet Song</ttm:title>
    <ttm:agent type="person" xml:id="v0"><ttm:name>Lead</ttm:name></ttm:agent>
    <ttm:agent type="person" xml:id="v1"><ttm:name>Guest</ttm:name></ttm:agent>
    <ttm:agent type="person" xml:id="v2"><ttm:name>Third</ttm:name></ttm:agent>
    <ttm:agent type="group" xml:id="vg"><ttm:name>Chorus</ttm:name></ttm:agent>
  </metadata></head>
  <body dur="180.500s"><div>
    <p begin="00:01.000" end="00:03.000" ttm:agent="v0"><span begin="00:01.000" end="00:01.800">Hello</span> <span begin="00:01.800" end="00:02.900">world</span><span ttm:role="x-bg"><span begin="00:02.000" end="00:02.800">(oh)</span></span></p>
    <p begin="00:04.000" end="00:06.000" ttm:agent="v1">Second voice</p>
    <p begin="00:07.000" end="00:09.000" ttm:agent="v2">Third voice</p>
    <p begin="00:10.000" end="00:12.000" ttm:agent="vg">Together now</p>
  </div></body>
</tt>"""
        song = model.parse_ttml(ttml, source="Unison")
        self.assertIsNotNone(song)
        self.assertTrue(song.words)
        self.assertAlmostEqual(song.length, 180.5, places=2)
        self.assertEqual(len(song.lines), 5)
        self.assertEqual(song.lines[0].voice, 0)
        self.assertTrue(song.lines[1].bg)
        self.assertEqual(song.lines[1].text, "(oh)")
        self.assertEqual(song.lines[2].voice, 1)
        self.assertEqual(song.lines[3].voice, 2)
        self.assertTrue(song.lines[4].group)

        # Round-trip via to_ttml and read_meta
        song.title = "Duet Song"
        song.source = "Unison"
        out_ttml = model.to_ttml(song)
        meta = model.read_meta(out_ttml)
        self.assertEqual(meta["title"], "Duet Song")
        self.assertEqual(meta["source"], "Unison")
        again = model.parse_ttml(out_ttml)
        self.assertEqual(len(again.lines), 5)
        self.assertTrue(again.lines[1].bg)
        self.assertEqual(again.lines[3].voice, 2)
        self.assertTrue(again.lines[4].group)

    def test_krc_decrypt_and_parse(self):
        plain_krc = "[1000,2000]<0,500,0>Hel<500,500,0>lo <1000,800,0>world\n"
        compressed = zlib.compress(plain_krc.encode("utf-8"))
        xored = bytes(b ^ model.KRC_KEY[i % 16] for i, b in enumerate(compressed))
        blob = b"krc1" + xored
        decrypted = model.krc_decrypt(blob)
        self.assertEqual(decrypted, plain_krc)
        song = model.parse_krc(decrypted)
        self.assertIsNotNone(song)
        self.assertTrue(song.words)
        self.assertEqual(song.lines[0].text, "Hello world")
        self.assertEqual(len(song.lines[0].words), 3)

    def test_yrc_qrc_richsync_and_shift(self):
        yrc = "[1000,2000](1000,500,0)One (1500,500,0)two\n[4000,2000](4000,1000,1)Duet\n[7000,2000](7000,1000,2)All\n"
        ysong = model.parse_yrc(yrc)
        self.assertIsNotNone(ysong)
        self.assertEqual(ysong.lines[0].text, "One two")
        self.assertEqual(ysong.lines[1].voice, 1)
        self.assertTrue(ysong.lines[2].group)

        qrc = '<Lyric_1 LyricType="1" LyricContent="[1000,2000]Hel(1000,500)lo (1500,500)you(2000,500)"/>'
        qsong = model.parse_qrc(qrc)
        self.assertIsNotNone(qsong)
        self.assertTrue(qsong.words)
        self.assertEqual(qsong.lines[0].text, "Hello you")

        rich = json.dumps([
            {"ts": 2.0, "te": 4.0, "x": "Hi there",
             "l": [{"c": "H", "o": 0.0}, {"c": "i", "o": 0.2}, {"c": " ", "o": 0.4},
                   {"c": "t", "o": 0.5}, {"c": "h", "o": 0.7}, {"c": "e", "o": 0.9},
                   {"c": "r", "o": 1.1}, {"c": "e", "o": 1.3}]}
        ])
        rsong = model.parse_richsync(rich)
        self.assertIsNotNone(rsong)
        self.assertTrue(rsong.words)
        self.assertEqual(rsong.lines[0].text, "Hi there")
        self.assertEqual(len(rsong.lines[0].words), 2)

        # Shift forward & backward (clamped at 0.0)
        moved = model.shifted(rsong, 1.5)
        self.assertAlmostEqual(moved.lines[0].time, 3.5)
        self.assertAlmostEqual(moved.lines[0].words[0][0], 3.5)
        clamped = model.shifted(rsong, -10.0)
        self.assertAlmostEqual(clamped.lines[0].time, 0.0)
        self.assertAlmostEqual(clamped.lines[0].words[0][0], 0.0)


class TestVoices(unittest.TestCase):
    def test_brackets(self):
        line = model.Line(1.0, "Sing it loud (yeah, yeah)",
                          [(1.0, 1.4, 0, 4), (1.4, 1.7, 5, 7), (1.7, 2.2, 8, 12),
                           (2.2, 2.6, 14, 19), (2.6, 3.0, 20, 24)], end=3.2)
        all_br = model.Line(4.0, "(oh oh)", [(4.0, 4.5, 1, 3), (4.5, 5.0, 4, 6)], end=5.5)
        song = model.Song([line, all_br], True)
        out = voices.apply(song, brackets=True, same_time=False, autosync=False)
        self.assertEqual(len(out.lines), 3)
        self.assertEqual(out.lines[0].text, "Sing it loud")
        self.assertTrue(out.lines[1].bg)
        self.assertEqual(out.lines[1].text, "(yeah, yeah)")
        self.assertEqual(len(out.lines[1].words), 2)
        self.assertEqual(out.lines[2].text, "oh oh")
        self.assertFalse(out.lines[2].bg)
        # Original untouched
        self.assertEqual(song.lines[0].text, "Sing it loud (yeah, yeah)")
        # Multi-group CJK backing joins with newline, Latin joins with ", "
        cjk_line = model.Line(6.0, "歌う (ああ) (おお)", end=9.0)
        lat_line = model.Line(10.0, "Sing (oh) (yeah)", end=13.0)
        multi = voices.apply(model.Song([cjk_line, lat_line], True), brackets=True, same_time=False, autosync=False)
        self.assertEqual(multi.lines[1].text, "(ああ\nおお)")
        self.assertEqual(multi.lines[3].text, "(oh, yeah)")

    def test_same_time(self):
        l1 = model.Line(2.0, "Main line", end=4.0)
        l2 = model.Line(2.0, "Echo line", end=4.0)
        l3 = model.Line(5.0, "Next line", end=7.0)
        song = model.Song([l1, l2, l3], True)
        out = voices.apply(song, brackets=False, same_time=True, autosync=False)
        self.assertFalse(out.lines[0].bg)
        self.assertTrue(out.lines[1].bg)
        self.assertFalse(out.lines[2].bg)

    def test_autosync(self):
        song = model.parse_plain("Short\nMuch longer lyric line here\nEnd")
        out = voices.apply(song, brackets=False, same_time=False, autosync=True, duration=60.0)
        self.assertTrue(out.synced)
        self.assertAlmostEqual(out.lines[0].time, 0.0)
        self.assertAlmostEqual(out.lines[-1].end, 60.0)
        self.assertGreater(out.lines[1].end - out.lines[1].time, out.lines[0].end - out.lines[0].time)


class TestCacheAndChoices(unittest.TestCase):
    def test_cache_put_get_copy_info_clear(self):
        with tempfile.TemporaryDirectory(prefix="lyricfy_cache_") as folder:
            c = cache_mod.Cache(folder=folder)
            song = model.parse_lrc("[00:01.00]<00:01.00>Hello <00:01.50>world<00:02.00>\n", source="Unison")
            song.title = "Hello"
            song.artist = "Artist"
            c.put("k1", song)

            files, size = c.info()
            self.assertEqual(files, 1)
            self.assertGreater(size, 50)

            got1 = c.get("k1")
            self.assertIsNotNone(got1)
            got1.title = "MUTATED"
            got2 = c.get("k1")
            self.assertEqual(got2.title, "Hello", "Cache.get() must return a safe copy")

            ram = c.peek_ram("k1")
            self.assertIsNotNone(ram)
            ram.source = "MUTATED_SOURCE"
            self.assertEqual(c.peek_ram("k1").source, "Unison", "peek_ram() must return a safe copy")

            # Disk reload after clearing RAM
            c.ram.clear()
            disk = c.get("k1")
            self.assertIsNotNone(disk)
            self.assertTrue(disk.words)
            self.assertEqual(c.level("k1")[0], 2)

            removed = c.clear()
            self.assertEqual(removed, 1)
            self.assertEqual(c.info()[0], 0)
            self.assertIsNone(c.get("k1"))

    def test_choices_and_shift(self):
        self.assertAlmostEqual(choices_mod.parse_shift("-0,4"), -0.4)
        self.assertAlmostEqual(choices_mod.parse_shift("\u22121.25 с"), -1.25)
        self.assertAlmostEqual(choices_mod.parse_shift("+2"), 2.0)
        self.assertAlmostEqual(choices_mod.parse_shift(""), 0.0)
        self.assertAlmostEqual(choices_mod.parse_shift("999"), choices_mod.SHIFT_LIMIT)
        self.assertAlmostEqual(choices_mod.parse_shift("-999"), -choices_mod.SHIFT_LIMIT)
        self.assertIsNone(choices_mod.parse_shift("not a number"))
        self.assertIsNone(choices_mod.parse_shift("nan"))

        s1 = model.parse_plain("Hello world", source="Genius")
        s2 = model.parse_plain("Hello world", source="LRCLIB")
        self.assertEqual(choices_mod.fingerprint(None), "")
        self.assertEqual(len(choices_mod.fingerprint(s1)), 16)
        self.assertNotEqual(choices_mod.fingerprint(s1), choices_mod.fingerprint(s2))

        with tempfile.TemporaryDirectory(prefix="lyricfy_choices_") as folder:
            ch = choices_mod.Choices(folder)
            ch.update("song_a", lambda e: e.update({"liked": "fp1", "blocked": ["fp0"], "offset": 0.5}))
            self.assertTrue(ch.chosen("song_a"))
            self.assertEqual(ch.liked("song_a"), "fp1")
            self.assertEqual(ch.blocked("song_a"), {"fp0"})

            # Persistence across reload
            ch2 = choices_mod.Choices(folder)
            self.assertEqual(ch2.liked("song_a"), "fp1")
            self.assertAlmostEqual(ch2.entry("song_a")["offset"], 0.5)


class TestTextMatching(unittest.TestCase):
    def test_title_artist_confidence(self):
        sim, conflict = text.title_match("Blinding Lights", "Blinding Lights")
        self.assertAlmostEqual(sim, 1.0)
        self.assertFalse(conflict)

        _, conflict_ver = text.title_match("Song Name", "Song Name (Live)")
        self.assertTrue(conflict_ver)

        _, conflict_part = text.title_match("Track Part 1", "Track Part 2")
        self.assertTrue(conflict_part)

        _, conflict_der = text.title_match("Love", "Loved")
        self.assertTrue(conflict_der)

        self.assertGreaterEqual(text.artist_match("Макс Корж", "Max Korzh"), 0.8)
        self.assertEqual(text.artist_match("Daft Punk feat. Pharrell", "Daft Punk"), 0.5)

        tr = text.Track("Blinding Lights", "The Weeknd", 200)
        self.assertGreaterEqual(text.confidence(tr, "Blinding Lights", "The Weeknd", True), search.SURE)
        self.assertLess(text.confidence(tr, "Completely Different", "Other Artist", True), search.SURE)


class TestSearch(unittest.TestCase):
    def test_four_tier_judge(self):
        tr = text.Track("Neon Night", "Artist", 180)
        syl_song = model.parse_krc("[1000,1000]<0,300,0>Ne<300,300,0>on <600,400,0>night\n", source="KuGou")
        syl_song.title, syl_song.artist, syl_song.length = "Neon Night", "Artist", 180

        word_song = model.parse_lrc("[00:01.00]<00:01.00>Neon <00:01.50>night<00:02.00>\n", source="Unison")
        word_song.title, word_song.artist, word_song.length = "Neon Night", "Artist", 180

        line_song = model.parse_lrc("[00:01.00]Neon night\n", source="LRCLIB")
        line_song.title, line_song.artist, line_song.length = "Neon Night", "Artist", 180

        wrong_len = model.parse_lrc("[00:01.00]Neon night\n", source="LRCLIB")
        wrong_len.title, wrong_len.artist, wrong_len.length = "Neon Night", "Artist", 220

        plain_song = model.parse_plain("Neon night", source="Genius")
        plain_song.title, plain_song.artist = "Neon Night", "Artist"

        s_syl = search.judge(tr, syl_song)
        s_word = search.judge(tr, word_song)
        s_line = search.judge(tr, line_song)
        s_len = search.judge(tr, wrong_len)
        s_plain = search.judge(tr, plain_song)

        self.assertTrue(s_syl[0] and s_syl[1] == 3)
        self.assertTrue(s_word[0] and s_word[1] == 2)
        self.assertTrue(s_line[0] and s_line[1] == 1)
        self.assertTrue(s_len[0] and s_len[1] == search.OTHER_LENGTH)
        self.assertTrue(s_plain[0] and s_plain[1] == 0)
        self.assertTrue(s_syl[1] > s_word[1] > s_line[1] > s_len[1] > s_plain[1])

    def test_sequential_vs_parallel_race(self):
        tr = text.Track("Starlight", "Muse", 240)

        def make_song(src, body, word=False):
            s = model.parse_lrc(body, source=src)
            s.title, s.artist, s.length = "Starlight", "Muse", 240
            return s

        calls = []
        calls_lock = threading.Lock()
        orig_services = dict(search.SERVICES)
        try:
            def mock_first(t):
                with calls_lock:
                    calls.append("unison")
                return make_song("Unison", "[00:01.00]<00:01.00>Far <00:01.50>away<00:02.00>\n", True)

            def mock_second(t):
                with calls_lock:
                    calls.append("lrclib")
                return make_song("LRCLIB", "[00:01.00]Far away\n", False)

            def mock_third(t):
                with calls_lock:
                    calls.append("genius")
                s = model.parse_plain("Far away", source="Genius")
                s.title, s.artist = "Starlight", "Muse"
                return s

            search.SERVICES["unison"] = mock_first
            search.SERVICES["lrclib"] = mock_second
            search.SERVICES["genius"] = mock_third

            # Sequential: first service wins, lower services are NEVER queried
            calls.clear()
            seq = search.Race(tr, ["unison", "lrclib", "genius"], wait=0.0, use_server=False, parallel=False)
            res = seq.run()
            self.assertIsNotNone(res)
            self.assertEqual(res[0], "unison")
            self.assertEqual(calls, ["unison"], "Sequential mode must stop on first confident match")
            self.assertEqual(seq.pending(), [])
            self.assertIsNone(seq.upgrade())

            # Sequential fallback when first returns None
            search.SERVICES["unison"] = lambda t: (calls.append("unison") or None)
            calls.clear()
            seq2 = search.Race(tr, ["unison", "lrclib", "genius"], wait=0.0, use_server=False, parallel=False)
            res2 = seq2.run()
            self.assertIsNotNone(res2)
            self.assertEqual(res2[0], "lrclib")
            self.assertEqual(calls, ["unison", "lrclib"], "Sequential mode queries strictly in order")

            # Parallel: queries all concurrently, higher tier wins
            def slow_first(t):
                time.sleep(0.05)
                with calls_lock:
                    calls.append("unison")
                return make_song("Unison", "[00:01.00]<00:01.00>Far <00:01.50>away<00:02.00>\n", True)

            search.SERVICES["unison"] = slow_first
            calls.clear()
            par = search.Race(tr, ["unison", "lrclib", "genius"], wait=0.3, use_server=False, parallel=True)
            res_p = par.run()
            self.assertIsNotNone(res_p)
            self.assertEqual(res_p[0], "unison")
            all_res = par.everything(deadline=2.0)
            self.assertEqual(len(all_res), 3)
            self.assertEqual(all_res[0][0], "unison")
        finally:
            search.SERVICES.clear()
            search.SERVICES.update(orig_services)
            search.close()


class TestTokens(unittest.TestCase):
    def test_remote_tokenize_and_fallback(self):
        song = model.Song([
            model.Line(1.0, "Hello world", end=3.0),
            model.Line(4.0, "Привет мир", end=6.0),
        ], True)
        recorded = {}

        class FakePane:
            def syllables(self, txt, flat):
                recorded[txt] = list(flat)

        class FakeResp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body

            def json(self):
                return self._body

        captured_reqs = []

        def ok_post(url, json=None, timeout=None):
            captured_reqs.append((url, json, timeout))
            return FakeResp(200, {
                "v": 1, "rev": 3,
                "results": [
                    [[0, 3], [3, 5], [6, 11]],      # Hel|lo world
                    [[0, 3], [3, 6], [7, 10]],      # При|вет мир
                ]
            })

        logs = []
        # 1. Remote success
        tokens.give(song, FakePane(), logs.append, need_predict=True, need_sounds=False,
                    remote=True, server_url="http://example.test:8000/search", post=ok_post)
        self.assertEqual(len(captured_reqs), 1)
        self.assertEqual(captured_reqs[0][0], "http://example.test:8000/tokenize")
        self.assertEqual(captured_reqs[0][1]["lines"][0], {"text": "Hello world", "ru": False})
        self.assertEqual(captured_reqs[0][1]["lines"][1], {"text": "Привет мир", "ru": True})
        self.assertEqual(recorded["Hello world"], [0, 3, 0, 3, 5, 0, 6, 11, 1])
        self.assertEqual(recorded["Привет мир"], [0, 3, 0, 3, 6, 0, 7, 10, 1])

        # 2. Remote failure -> graceful fallback to local syllables.py
        recorded.clear()

        def failing_post(url, json=None, timeout=None):
            raise OSError("connection refused")

        tokens.give(song, FakePane(), logs.append, need_predict=True, need_sounds=False,
                    remote=True, server_url="http://example.test:8000", post=failing_post)
        self.assertIn("Hello world", recorded)
        self.assertIn("Привет мир", recorded)
        self.assertTrue(len(recorded["Hello world"]) >= 6)

        # 3. Invalid remote spans -> graceful fallback to local syllables.py
        recorded.clear()

        def bad_spans_post(url, json=None, timeout=None):
            return FakeResp(200, {"results": [[[0, 999]], [[5, 2]]]})

        tokens.give(song, FakePane(), logs.append, need_predict=True, need_sounds=False,
                    remote=True, server_url="http://example.test:8000", post=bad_spans_post)
        self.assertIn("Hello world", recorded)
        self.assertIn("Привет мир", recorded)

        # 4. PERF-04 gating: off -> zero remote & zero pane calls
        recorded.clear()
        captured_reqs.clear()
        tokens.give(song, FakePane(), logs.append, need_predict=False, need_sounds=False,
                    remote=True, server_url="http://example.test:8000", post=ok_post)
        self.assertEqual(captured_reqs, [])
        self.assertEqual(recorded, {})


class TestWordsAndSettingsStrings(unittest.TestCase):
    def test_words_table_integrity(self):
        self.assertGreater(len(words.WORDS), 100)
        for key, pair in words.WORDS.items():
            self.assertIsInstance(key, str)
            self.assertIsInstance(pair, tuple)
            self.assertEqual(len(pair), 2, "WORDS[%r] must be (uk, en)" % key)
            self.assertTrue(pair[0] and pair[1], "WORDS[%r] has empty translation" % key)
        # Check tr() returns Russian by default
        self.assertEqual(words.tr("Параллельный поиск"), "Параллельный поиск")
        self.assertIn("Параллельный поиск", words.UK)
        self.assertIn("Параллельный поиск", words.EN)
        self.assertIn("Токенизация с сервера", words.EN)
        self.assertIn("Скопировать debug-лог", words.EN)

    def test_settings_ui_strings_exist_in_words(self):
        settings_path = os.path.join(LYRICFY_DIR, "lyricfy_py", "settings.py")
        with open(settings_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=settings_path)

        cyrillic = re.compile(r"[А-Яа-яЁё]")
        ui_strings = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                # tr("...") or ui.<method>("...", ...) or switch("...", ...)
                func_name = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in ("tr", "section", "note", "toggle", "choice", "action", "toast", "switch"):
                    for arg in node.args[:2]:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and cyrillic.search(arg.value):
                            ui_strings.add(arg.value)

        # Also check module-level constant tuples containing UI strings
        for const_name in ("PAUSE_CURVES", "SWEEP_CURVES", "SWEEP_WORD_CURVES", "WHEEL_MODES",
                           "LINE_CHOICES", "SCROLL_TIMING_CHOICES", "VIEW_CHOICES",
                           "VIEW_TOGGLES", "ALL_CAPS_BG_TOGGLE", "ON_OFF_EFFECTS", "VOICE_TOGGLES",
                           "VOICE_CHOICES", "GESTURE_TOGGLES", "SCRUB_TOGGLES", "SCRUB_CHOICES",
                           "SHADOW_EFFECT", "VIEWER_EFFECTS", "ADV_SWEEP_CHOICES", "ADV_SWEEP_REVERSE_TOGGLE",
                           "ADV_SWEEP_SOFT_CHOICE", "ADV_CHAR_RAMP_TOGGLE", "ADV_CHAR_RAMP_CHOICE",
                           "ADV_SCROLL_CHOICES", "ADV_WHEEL_CHOICES", "ADV_UNFILLED_CHOICE",
                           "ADV_BLUR_CHOICE", "ADV_GAP_CHOICE", "ADV_PAUSE_CHOICES", "ADV_PILL_CHOICES"):
            val = getattr(settings, const_name)
            stack = [val]
            while stack:
                cur = stack.pop()
                if isinstance(cur, str) and cyrillic.search(cur):
                    ui_strings.add(cur)
                elif isinstance(cur, (list, tuple)):
                    stack.extend(cur)

        missing = sorted(s for s in ui_strings if s not in words.WORDS)
        self.assertEqual(missing, [], "Missing translations in words.py for settings.py strings: %r" % missing)


class TestSettingsPage(unittest.TestCase):
    def test_settings_page_executes_cleanly(self):
        from unittest.mock import patch
        java = types.ModuleType("java")
        java.jarray = lambda *args: None
        java.jclass = lambda *args: None
        with patch.dict(sys.modules, {"java": java}):
            fonts = importlib.import_module("lyricfy_py.fonts")
            class Api:
                def __init__(self, custom, multi):
                    self.values = {"font_custom": custom, "font_multi": multi}
                def get(self, key, default=None):
                    return self.values.get(key, default)
                def set(self, key, value):
                    self.values[key] = value
            class LyricFy:
                cache = types.SimpleNamespace(info=lambda: (0, 0))
                def __init__(self, adv=False, fx_vals=None):
                    self._adv = adv
                    self._fx = list(fx_vals) if fx_vals is not None else list(settings.FX_DEFAULTS)
                def setting(self, key):
                    return key == "pane" or (key == "advanced_fx" and self._adv)
                def fx(self):
                    return self._fx
                def order(self):
                    return []
                def configure_pane(self): pass
            class UI:
                dev = False
                def __init__(self):
                    self.sections, self.choices, self.asks, self.toasts = [], {}, [], []
                def section(self, title): self.sections.append(title)
                def choice(self, title, labels, index, changed): self.choices[title] = changed
                def ask_text(self, *args, **kwargs): self.asks.append((args, kwargs))
                def toggle(self, *args): pass
                def action(self, *args): pass
                def note(self, *args): pass
                def toast(self, *args): self.toasts.append(args[0])
                def refresh(self): pass
            for custom, multi in ((False, False), (True, False), (True, True)):
                with self.subTest(custom=custom, multi=multi):
                    ui = UI()
                    api = Api(custom, multi)
                    settings.page(api, LyricFy(), ui)
                    ui.choices["Мин. толщина текста"](1)
                    self.assertGreater(api.get("font_main_min_w"), 0)
                    if custom:
                        api.set("font_vector_morph", True)
                        settings.page(api, LyricFy(), ui)
                        self.assertIn("Неактивный шрифт (морф)", ui.choices)
                        if multi:
                            for in_slot in fonts.INACTIVE_SLOT_ORDER:
                                self.assertIn(fonts.slot_label(in_slot), ui.choices)
                            self.assertIn("Неактивный: Иероглифы (CJK)", ui.choices)
                        with tempfile.NamedTemporaryFile(suffix=".ttf") as font:
                            font.write(b"\x00\x01\x00\x00" + bytes(8)); font.flush()
                            api.set(fonts.path_key(fonts.SLOT_DEFAULT), font.name)
                            ui.choices["Макс. толщина текста"](2)
                            self.assertTrue(ui.toasts)
                    self.assertIn("LyricFy: шрифты", ui.sections)
                    if custom:
                        slots = fonts.SLOT_ORDER if multi else fonts.SLOT_ORDER_SINGLE
                        for slot in slots:
                            self.assertIn(fonts.slot_label(slot), ui.choices)
                        ui.choices[fonts.slot_label(slots[0])](3)
                        self.assertEqual(ui.asks[-1][0][0], "Ссылка на шрифт")
                        self.assertEqual(ui.asks[-1][1]["hint"], "https://.../font.ttf")
            # Exercise advanced_fx + Classic Sweep (P_BRIGHTNESS == 1) + 3D Wheel
            fx_sweep = list(settings.FX_DEFAULTS)
            fx_sweep[settings.P_BRIGHTNESS] = 1
            fx_sweep[settings.P_WHEEL] = 0
            ui_adv = UI()
            settings.page(Api(False, False), LyricFy(adv=True, fx_vals=fx_sweep), ui_adv)
            self.assertIn("Как загорается", ui_adv.choices)
            self.assertIn("Текст без таймингов", ui_adv.choices)
            self.assertIn("Кривая заливки", ui_adv.choices)
            self.assertIn("Кривая пословной заливки", ui_adv.choices)
            self.assertIn("Скорость прокрутки, мс", ui_adv.choices)
            self.assertIn("Радиус мельницы, %", ui_adv.choices)


class TestDiagRingBufferAndPyCompile(unittest.TestCase):
    def test_diag_ring_buffer_and_export(self):
        # Verify LyricFy.record / export_diag without requiring Android runtime
        succubus_path = os.path.join(LYRICFY_DIR, "succubus.py")
        with open(succubus_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("collections.deque(maxlen=400)", src)
        self.assertIn('"parallel_search": True', src)
        self.assertIn('"remote_tokenizer": False', src)

        # Extract record() and export_diag() behavior by exercising a lightweight harness
        tree = ast.parse(src, filename=succubus_path)
        lyricfy_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LyricFy")
        methods = {n.name: n for n in lyricfy_cls.body if isinstance(n, ast.FunctionDef)}
        self.assertIn("record", methods)
        self.assertIn("export_diag", methods)

        # Compile just record & export_diag onto a dummy instance to verify bounded maxlen=400 and formatting
        mod_ast = ast.Module(body=[methods["record"], methods["export_diag"]], type_ignores=[])
        ns = {"time": time, "_state": {}}
        exec(compile(mod_ast, succubus_path, "exec"), ns)

        class DummyPane:
            def describe(self, view, limit):
                return "rows 12, with words 10, guessed 0, full false"

        class DummyLink:
            def view(self):
                return object()

        class DummyLyricFy:
            def __init__(self):
                self.diag = collections.deque(maxlen=400)
                self.pane = DummyPane()

            def setting(self, key):
                return {"pane": True, "parallel_search": True, "remote_tokenizer": False}[key]

            def token_flags(self):
                return (False, False)

            def order(self):
                return ["unison", "lrclib"]

        DummyLyricFy.record = ns["record"]
        DummyLyricFy.export_diag = ns["export_diag"]
        ns["_state"]["link"] = DummyLink()

        lf = DummyLyricFy()
        for i in range(520):
            lf.record("evt", "item-%d" % i)
        self.assertEqual(len(lf.diag), 400, "Ring buffer must stay bounded at maxlen=400")
        exported = lf.export_diag()
        self.assertIn("=== LyricFy Debug Log ===", exported)
        self.assertIn("rows 12, with words 10", exported)
        self.assertIn("item-519", exported)
        self.assertNotIn("item-0\n", exported)

    def test_py_compile_all_lyricfy_py_files(self):
        py_files = sorted(glob.glob(os.path.join(LYRICFY_DIR, "**", "*.py"), recursive=True))
        self.assertTrue(len(py_files) >= 10, "Expected >= 10 Python files in modules/lyricfy/")
        for path in py_files:
            py_compile.compile(path, doraise=True)




class TestFontsValidation(unittest.TestCase):
    def test_variable_font_fvar_parser(self):
        import struct
        from lyricfy_py import fonts
        header = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", 1, 0, 0, 0)
        axis = struct.pack(">4siiiHH", b"wght", 100 << 16, 400 << 16, 900 << 16, 0, 256)
        fvar = struct.pack(">HHHHHHHH", 1, 0, 16, 2, 1, 20, 0, 0) + axis
        font = header + struct.pack(">4sIII", b"fvar", 0, 28, len(fvar)) + fvar
        self.assertEqual(fonts.parse_variable_weight_axis(font), (100.0, 400.0, 900.0))
        self.assertEqual(fonts.parse_variable_weight_axis(b"OTTO" + font[4:]), (100.0, 400.0, 900.0))
        ttc = b"ttcf" + struct.pack(">III", 0x10000, 1, 16) + font[:12] + struct.pack(">4sIII", b"fvar", 0, 44, len(fvar)) + fvar
        self.assertEqual(fonts.parse_variable_weight_axis(ttc), (100.0, 400.0, 900.0))
        self.assertIsNone(fonts.parse_variable_weight_axis(header))
        for n in range(len(font)):
            self.assertIsNone(fonts.parse_variable_weight_axis(font[:n]))
        with tempfile.NamedTemporaryFile(suffix=".ttf") as f:
            f.write(header); f.flush()
            api = types.SimpleNamespace(get=lambda key, default=None: {"font_custom": True, fonts.path_key(fonts.SLOT_DEFAULT): f.name}.get(key, default))
            ok, msg = fonts.check_weight_support(api)
            self.assertFalse(ok)
            self.assertTrue(msg)

    def test_fonts_validation(self):
        from unittest.mock import patch
        java = types.ModuleType("java")
        java.jarray = lambda *args: None
        java.jbyte = int
        java.jclass = lambda *args: None
        with patch.dict(sys.modules, {"java": java}):
            fonts_mod = importlib.reload(importlib.import_module("lyricfy_py.fonts"))
        self.assertIsNone(fonts_mod.validate_font_bytes(b"\x00\x01\x00\x00dummy"))
        self.assertIsNone(fonts_mod.validate_font_bytes(b"OTTOdummy"))
        self.assertIsNone(fonts_mod.validate_font_bytes(b"ttcfdummy"))

        self.assertIsNotNone(fonts_mod.validate_font_bytes(b""))
        self.assertIsNotNone(fonts_mod.validate_font_bytes(b"<html>not a font</html>"))
        self.assertIsNotNone(fonts_mod.validate_font_bytes(b"junkbytes"))
        too_big = b"\x00\x01\x00\x00" + (b"0" * (fonts_mod.MAX_BYTES + 1))
        self.assertIsNotNone(fonts_mod.validate_font_bytes(too_big))

        # GitHub blob URL normalization & signed Java byte array conversion
        self.assertEqual(
            fonts_mod.normalize_font_url("https://github.com/user/repo/blob/main/font.ttf"),
            "https://raw.githubusercontent.com/user/repo/main/font.ttf",
        )
        self.assertEqual(fonts_mod._bytes([-1, 0, 127, -128], 4), bytes([255, 0, 127, 128]))

        # Dynamic tags.pick_file resolution inside packed .elyx plugin package
        fake_tags = types.ModuleType("succubus_elyx.tags")
        fake_tags.pick_file = lambda *a, **kw: True
        fake_tags.listen = lambda *a, **kw: True
        FakePlugin = type("FakePlugin", (), {"__module__": "succubus_elyx.plugin"})
        fake_api = types.SimpleNamespace(plugin=FakePlugin())
        with patch.dict(sys.modules, {"succubus_elyx.tags": fake_tags}):
            self.assertIs(fonts_mod._resolve_pick_file(fake_api), fake_tags.pick_file)

        # succubus.py must update Pane.defaultCustomFonts via fonts(None, arr) when host is None
        with open(os.path.join(ROOT, "modules", "lyricfy", "succubus.py"), "r", encoding="utf-8") as f:
            self.assertIn("self.pane.fonts(None, arr)", f.read())

        # .ttc support & per-script inactive font slots
        self.assertIn(".ttc", fonts_mod.FONT_EXTS)
        self.assertEqual(fonts_mod._safe_ext("NotoSansCJK-VF.ttc"), ".ttc")

        # 64 MB limit supports full CJK static fonts (e.g. 27-30 MB Resource Han Rounded)
        self.assertGreaterEqual(fonts_mod.MAX_BYTES, 64 * 1024 * 1024)
        self.assertIsNone(fonts_mod._validate_font_header(b"\x00\x01\x00\x00", 30 * 1024 * 1024))
        self.assertIn("64 МБ", fonts_mod._validate_font_header(b"\x00\x01\x00\x00", fonts_mod.MAX_BYTES + 1))

        # file_supports_variable_weight reads SFNT/TTC headers + fvar without loading whole file
        import struct
        header = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", 1, 0, 0, 0)
        axis = struct.pack(">4siiiHH", b"wght", 100 << 16, 400 << 16, 900 << 16, 0, 256)
        fvar = struct.pack(">HHHHHHHH", 1, 0, 16, 2, 1, 20, 0, 0) + axis
        vf_ttf = header + struct.pack(">4sIII", b"fvar", 0, 28, len(fvar)) + fvar
        vf_ttc = b"ttcf" + struct.pack(">III", 0x10000, 1, 16) + header + struct.pack(">4sIII", b"fvar", 0, 44, len(fvar)) + fvar
        with tempfile.TemporaryDirectory(prefix="lfy_fvar_") as tmp:
            p_var = os.path.join(tmp, "var.ttf")
            p_ttc = os.path.join(tmp, "var.ttc")
            p_stat = os.path.join(tmp, "static.ttf")
            for p, content in ((p_var, vf_ttf), (p_ttc, vf_ttc), (p_stat, header)):
                with open(p, "wb") as fh:
                    fh.write(content)
            fonts_mod._fvar_cache.clear()
            self.assertTrue(fonts_mod.file_supports_variable_weight(p_var))
            self.assertTrue(fonts_mod.file_supports_variable_weight(p_ttc))
            self.assertFalse(fonts_mod.file_supports_variable_weight(p_stat))

    def test_cjk_font_morph_and_multi_inactive_slots(self):
        from unittest.mock import patch

        class FakeTypeface:
            @staticmethod
            def createFromFile(path):
                return ("TF", str(path))

        java = types.ModuleType("java")
        java.jarray = lambda typ: (lambda n_or_list: list(n_or_list) if isinstance(n_or_list, list) else [None] * n_or_list)
        java.jbyte = int
        java.jint = int
        java.jclass = lambda name: FakeTypeface if name == "android.graphics.Typeface" else (str if name == "java.lang.String" else None)

        with patch.dict(sys.modules, {"java": java}):
            fonts_mod = importlib.reload(importlib.import_module("lyricfy_py.fonts"))
            fonts_mod._cache.clear()
            with tempfile.TemporaryDirectory(prefix="lfy_cjk_fonts_") as tmp:
                def_f = os.path.join(tmp, "default.ttf")
                cjk_f = os.path.join(tmp, "cjk.ttf")
                in_def_f = os.path.join(tmp, "inactive.ttf")
                in_cjk_f = os.path.join(tmp, "inactive_cjk.ttf")
                for p in (def_f, cjk_f, in_def_f, in_cjk_f):
                    with open(p, "wb") as fh:
                        fh.write(b"\x00\x01\x00\x00" + bytes(16))

                store = {
                    "font_custom": True,
                    "font_multi": True,
                    "font_vector_morph": True,
                    fonts_mod.path_key(fonts_mod.SLOT_DEFAULT): def_f,
                    fonts_mod.path_key(fonts_mod.SLOT_CJK): cjk_f,
                    fonts_mod.path_key(fonts_mod.SLOT_INACTIVE): in_def_f,
                    fonts_mod.path_key(fonts_mod.SLOT_INACTIVE_CJK): in_cjk_f,
                    "font_main_min_w": 300,
                    "font_main_max_w": 800,
                }
                api = types.SimpleNamespace(
                    get=lambda k, d=None: store.get(k, d),
                    set=lambda k, v: store.__setitem__(k, v),
                    log=lambda *a: None,
                )

                # Multi-font enabled: both active and inactive CJK slots populate slot 4.
                inactive_arr, active_paths, weights = fonts_mod.build_font_morph_args(api)
                self.assertEqual(inactive_arr[fonts_mod.SLOT_DEFAULT], ("TF", in_def_f))
                self.assertEqual(inactive_arr[fonts_mod.SLOT_CJK], ("TF", in_cjk_f))
                self.assertEqual(active_paths[fonts_mod.SLOT_CJK], cjk_f)
                self.assertEqual(weights, [300, 800, 0, 0, 1])

                # Single-font mode: must NOT leak SLOT_CJK path or SLOT_INACTIVE_CJK.
                store["font_multi"] = False
                inactive_single, active_single, _ = fonts_mod.build_font_morph_args(api)
                self.assertEqual(inactive_single[fonts_mod.SLOT_DEFAULT], ("TF", in_def_f))
                self.assertIsNone(inactive_single[fonts_mod.SLOT_CJK])
                self.assertEqual(active_single[fonts_mod.SLOT_DEFAULT], def_f)
                self.assertIsNone(active_single[fonts_mod.SLOT_CJK])

                # Unset per-script inactive slot reports "Как активный".
                store.pop(fonts_mod.path_key(fonts_mod.SLOT_INACTIVE_CJK), None)
                self.assertEqual(fonts_mod.slot_status(api, fonts_mod.SLOT_INACTIVE_CJK), "Как активный")
                self.assertIn("Как активный", words.WORDS)

                # clear_all wipes per-script inactive slots too.
                store[fonts_mod.path_key(fonts_mod.SLOT_INACTIVE_LATIN)] = in_cjk_f
                fonts_mod.clear_all(api)
                self.assertEqual(store.get(fonts_mod.path_key(fonts_mod.SLOT_INACTIVE_LATIN)), "")
                self.assertEqual(store.get(fonts_mod.path_key(fonts_mod.SLOT_INACTIVE_CJK)), "")

        # Java regressions: FontMorph must preserve custom CJK fonts, stamp cache keys, set builder weight,
        # skip outline morph on CJK, and ClassicLineSweep must not hardcode SCRIPT_DEFAULT.
        with open(os.path.join(JAVA_SRC_DIR, "FontMorph.java"), "r", encoding="utf-8") as f:
            fm_src = _strip_java_comments(f.read())
        self.assertIn(".setWeight(w)", fm_src, "FontMorph must call Typeface.Builder.setWeight(w) for fallback weight")
        self.assertIn("fileStamp(", fm_src, "FontMorph RAMP_CACHE key must include file stamp so replaced slot files refresh")
        self.assertIn("LyricsMath.allowOutlineMorph(", fm_src, "FontMorph must guard PathMeasure morphing via allowOutlineMorph")
        self.assertIn("LyricsMath.parseWeightAxis(", fm_src, "FontMorph must use TTC-aware LyricsMath.parseWeightAxis")
        self.assertRegex(fm_src, r"if\s*\(\s*!isCustom\s*\)", "FontMorph must never overwrite custom fonts with SANS_SERIF")

        with open(os.path.join(JAVA_SRC_DIR, "LyricsRenderer.java"), "r", encoding="utf-8") as f:
            ren_src = _strip_java_comments(f.read())
        self.assertIn("drawClassicSweepRowRuns(", ren_src, "ClassicLineSweep must render per-script font runs")
        self.assertNotIn("resolveMorphWeightFace(LyricsMath.SCRIPT_DEFAULT, isBacking, activeMix", ren_src)


class TestHostDevChannel(unittest.TestCase):
    def test_host_dev_channel_no_stable_downgrade(self):
        host_path = os.path.join(ROOT, "sculpt", "modules", "host.py")
        mod_name = "sculpt_modules_host_test_%d" % int(time.time() * 1000)
        spec = importlib.util.spec_from_file_location(mod_name, host_path)
        host_mod = importlib.util.module_from_spec(spec)
        # Provide minimal package context attributes expected by relative-ish imports? host uses absolute local imports.
        # It imports from ..common, ..storage, ..trust, .compat - so load as package module is tricky.
        # Instead evaluate just ModuleHost.updates logic by constructing a lightweight stub class.
        self.assertTrue(os.path.isfile(host_path))
        with open(host_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("dev_on and _is_dev_version(cur)", src)

        # Functional behavior check via a tiny fake host using the real method logic.
        class FakeHost:
            catalog = {"modules": [{"id": "lyricfy", "version": "1.9.8", "signed_by": "ok"}]}

            def installed(self):
                return [{"id": "lyricfy", "version": "0.1.0-dev.4"}]

            def _dev_channel(self):
                return True

        FakeHost.updates = host_mod.ModuleHost.updates if False else None

        # Recreate updates behavior by importing function pieces from module via exec on a stub.
        # Simpler: use source-level assertion + a local replica check through imported helpers.
        # Build a minimal object with the actual method from source using types.
        # We'll load the module via a fake package structure.
        # Create temp package layout.
        import types as _types
        tmp = tempfile.mkdtemp(prefix="lf_host_")
        try:
            pkg = os.path.join(tmp, "sculpt")
            mods = os.path.join(pkg, "modules")
            os.makedirs(mods, exist_ok=True)
            for d in (pkg, mods):
                with open(os.path.join(d, "__init__.py"), "w", encoding="utf-8") as f:
                    f.write("")
            # Stub dependencies
            with open(os.path.join(pkg, "common.py"), "w", encoding="utf-8") as f:
                f.write("VERSION='0.0.0'\ndef _log(*a,**k): pass\n")
            with open(os.path.join(pkg, "storage.py"), "w", encoding="utf-8") as f:
                f.write("def data_dir(): return '.'\n")
            with open(os.path.join(pkg, "trust.py"), "w", encoding="utf-8") as f:
                f.write("def module_signer(x): return None\n")
            with open(os.path.join(mods, "compat.py"), "w", encoding="utf-8") as f:
                f.write("def describe(e): return str(e)\ndef run_plugin_file(*a,**k): return None,None,None\n")
            # Copy host.py
            shutil.copy(host_path, os.path.join(mods, "host.py"))
            # Also need sculpt.i18n? imported inside in_language; not needed.
            sys.path.insert(0, tmp)
            try:
                for name in list(sys.modules):
                    if name == "sculpt" or name.startswith("sculpt."):
                        # don't evict real project modules outside tmp? but tmp first
                        pass
                # import as package
                host = importlib.import_module("sculpt.modules.host")
                # ensure our tmp one
                self.assertTrue(host.__file__.replace('\\\\','/').startswith(tmp.replace('\\\\','/')))
                obj = host.ModuleHost.__new__(host.ModuleHost)
                obj.catalog = {"modules": [{"id": "lyricfy", "version": "1.9.8", "signed_by": "ok"}]}
                obj.installed = lambda: [{"id": "lyricfy", "version": "0.1.0-dev.4"}]
                obj._dev_channel = lambda: True
                self.assertEqual(obj.updates(), [])
            finally:
                if tmp in sys.path:
                    sys.path.remove(tmp)
                for name in list(sys.modules):
                    mod = sys.modules.get(name)
                    fn = getattr(mod, "__file__", "") or ""
                    if fn.replace("\\\\","/").startswith(tmp.replace("\\\\","/")) or name == "sculpt" or name.startswith("sculpt."):
                        # only remove ones from tmp
                        if fn.replace("\\\\","/").startswith(tmp.replace("\\\\","/")):
                            sys.modules.pop(name, None)
                sys.modules.pop("sculpt.modules.host", None)
                sys.modules.pop("sculpt.modules", None)
                sys.modules.pop("sculpt", None)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
