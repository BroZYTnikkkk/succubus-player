# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Builds sculpt/icon_paths.py: the Succubus design's own thin icons, Tabler's outlines (MIT license) turned into
one SVG path string each, read by sculpt.SvgPath on the phone. The icons are the values of icons.SUCCUBUS; run it
when that map changes:

    python build_icons.py
"""

import ast
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ElementTree
from pathlib import Path

VERSION = "3.56.0"  # @tabler/icons: pinned, so a rebuild draws the same icons
SOURCE = "https://cdn.jsdelivr.net/npm/@tabler/icons@%s/icons/outline/%s.svg"
HERE = Path(__file__).parent
OUT = HERE / "sculpt" / "icon_paths.py"
LICENSE = """MIT License

Copyright (c) 2020-2026 Paweł Kuna

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""

LUCIDE_LICENSE = """ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright
(c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."""


def icon_names():
    """The icon names icons.SUCCUBUS maps to, read from its source (that module needs the phone to import)."""
    tree = ast.parse((HERE / "sculpt" / "icons.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SUCCUBUS" for t in node.targets):
            return sorted(set(ast.literal_eval(node.value).values()))
    raise SystemExit("icons.SUCCUBUS not found")


# the design's own drawings in Tabler's style (24 grid, round ends), for what no Tabler icon says well
OWN = {
    # the library: two record sleeves upright and one leaning, on a shelf
    "records-shelf": ("M5 6h1a1 1 0 0 1 1 1v10a1 1 0 0 1 -1 1h-1a1 1 0 0 1 -1 -1v-10a1 1 0 0 1 1 -1z"
                      "M10 4h1a1 1 0 0 1 1 1v12a1 1 0 0 1 -1 1h-1a1 1 0 0 1 -1 -1v-12a1 1 0 0 1 1 -1z"
                      "M14.4 6.9l2.9 -.8l3 11.6l-2.9 .8zM3 20.5h18"),
    # Mornye Link: a monitor on its stand and a phone, Lucide's monitor-smartphone (ISC, LUCIDE_LICENSE) with the
    # stand put under the screen's middle (BroNik 2026-12-09: "the foot is not in the center")
    "link-devices": ("M18 8v-2a2 2 0 0 0 -2 -2h-12a2 2 0 0 0 -2 2v7a2 2 0 0 0 2 2h8M10 15v4M7.5 19h5"
                     "M18 12h2a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-2a2 2 0 0 1 -2 -2v-6a2 2 0 0 1 2 -2z"),
    # the Player tab, as the client's was: a round play mark inside a circle
    "player-circle": ("M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0"
                      "M10 9.3v5.4a.7 .7 0 0 0 1.05 .6l4.3 -2.7a.7 .7 0 0 0 0 -1.2l-4.3 -2.7a.7 .7 0 0 0 -1.05 .6z"),
}

NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")


def num(value):
    text = ("%.3f" % float(value)).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def shape_path(tag, a):
    """One SVG element as path data."""
    get = lambda key, default=0.0: float(a.get(key, default))
    if tag == "path":
        return a["d"]
    if tag == "circle":
        cx, cy, r = get("cx"), get("cy"), get("r")
        return "M%s %sa%s %s 0 1 0 %s 0a%s %s 0 1 0 %s 0z" % (num(cx - r), num(cy), num(r), num(r), num(2 * r),
                                                           num(r), num(r), num(-2 * r))
    if tag == "ellipse":
        cx, cy, rx, ry = get("cx"), get("cy"), get("rx"), get("ry")
        return "M%s %sa%s %s 0 1 0 %s 0a%s %s 0 1 0 %s 0z" % (num(cx - rx), num(cy), num(rx), num(ry), num(2 * rx),
                                                           num(rx), num(ry), num(-2 * rx))
    if tag == "line":
        return "M%s %sL%s %s" % (num(get("x1")), num(get("y1")), num(get("x2")), num(get("y2")))
    if tag in ("polyline", "polygon"):
        points = NUMBER.findall(a["points"])
        pairs = ["%s %s" % (num(points[i]), num(points[i + 1])) for i in range(0, len(points) - 1, 2)]
        return "M" + "L".join(pairs) + ("z" if tag == "polygon" else "")
    if tag == "rect":
        x, y, w, h = get("x"), get("y"), get("width"), get("height")
        rx = get("rx", a.get("ry", 0))
        ry = get("ry", a.get("rx", 0))
        if rx <= 0:
            return "M%s %sh%sv%sh%sz" % (num(x), num(y), num(w), num(h), num(-w))
        return ("M%s %sh%sa%s %s 0 0 1 %s %sv%sa%s %s 0 0 1 %s %sh%sa%s %s 0 0 1 %s %sv%sa%s %s 0 0 1 %s %sz"
                % (num(x + rx), num(y), num(w - 2 * rx), num(rx), num(ry), num(rx), num(ry), num(h - 2 * ry),
                   num(rx), num(ry), num(-rx), num(ry), num(-(w - 2 * rx)), num(rx), num(ry), num(-rx), num(-ry),
                   num(-(h - 2 * ry)), num(rx), num(ry), num(rx), num(-ry)))
    raise ValueError("unknown SVG element " + tag)


def icon_path(name):
    if name in OWN:
        return OWN[name]
    with urllib.request.urlopen(SOURCE % (VERSION, name), timeout=30) as reply:
        text = reply.read().decode("utf-8")
    root = ElementTree.fromstring(text[text.index("<svg"):])
    parts = []
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag == "svg" or element.get("stroke") == "none":  # Tabler's invisible 24 x 24 frame
            continue
        parts.append(shape_path(tag, element.attrib))
    return "".join(parts)


def main():
    paths = {}
    for name in icon_names():
        paths[name] = icon_path(name)
        print("  " + name)
    lines = ['# Succubus Player for exteraGram. Generated by build_icons.py: do not edit by hand.',
             '# Icons: Tabler Icons %s (https://tabler.io/icons), under this license:' % VERSION, '#']
    lines += [("# " + line).rstrip() for line in LICENSE.splitlines()]
    lines += ['#', '# link-devices: from Lucide (https://lucide.dev, monitor-smartphone), under this license:', '#']
    lines += [("# " + line).rstrip() for line in LUCIDE_LICENSE.splitlines()]
    lines += ['', '"""SVG path data of the Succubus design\'s thin icons, on a 24 x 24 grid, stroked (never filled)."""', '',
              'PATHS = {']
    for name in sorted(paths):
        lines.append("    %s: %s," % (json.dumps(name), json.dumps(paths[name])))
    lines.append("}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("wrote %s, %d icons" % (OUT, len(paths)))


if __name__ == "__main__":
    sys.exit(main())
