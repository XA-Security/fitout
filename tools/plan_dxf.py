#!/usr/bin/env python3
"""plan_dxf.py - export a fitout scene.json as a DXF drawing your architect or contractor can open in CAD.

Usage:
    python3 tools/plan_dxf.py <scene.json> <out.dxf> [--units mm|m|in|ft]

Writes AutoCAD R12 ASCII DXF, the version AutoCAD, Revit, SketchUp, BricsCAD, LibreCAD, QCAD,
Illustrator and Inkscape all read. Pure Python, no dependencies.

North is up in CAD: plan y (south) is flipped. Default units are millimetres (the drawing says so
on its accuracy line, and $INSUNITS is set). It draws what the 2D plan draws, sorted onto layers
with US National CAD Standard names so they land where a drafter expects:

    A-WALL       existing walls and columns     A-GLAZ       glazing and glass partitions
    A-WALL-NEW   walls to build (blue)          A-DOOR       door leaves and swings
    A-WALL-DEMO  walls to remove (red, dashed)  A-FLOR-OTLN  the measured shell
    A-WALL-OPT   options / unverified (dashed)  A-AREA       room outlines (area polygons)
    A-OVHD       overhead bulkheads (dashed)    A-FURN, A-FURN-NEW (new millwork), A-CASE, A-FLOR-PATT, A-LITE, A-PLNT
    A-ANNO-TEXT  room names, areas, title       A-ANNO-DIMS  overall dimension strings

Every polyline is a closed POLYLINE in drawing units, so areas can be queried in CAD directly.
The accuracy line (about ±0.1 m from a phone scan) is written on the drawing: a DXF is easy to
mistake for a survey, and it is not one.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan_svg import BAD_SCENE, SQFT, area, bad_scene, classify, dim_text, inside, load_scene, place_labels  # noqa: E402  (same rules as the 2D plan)

UNITS = {"mm": (1000.0, 4, "millimetres"), "m": (1.0, 6, "metres"),
         "in": (1 / 0.0254, 1, "inches"), "ft": (1 / 0.3048, 2, "feet")}
# layer: (ACI colour, linetype)
LAYERS = {
    "A-WALL": (7, "CONTINUOUS"), "A-WALL-NEW": (5, "CONTINUOUS"), "A-WALL-DEMO": (1, "DASHED"),
    "A-WALL-OPT": (8, "DASHED"), "A-OVHD": (8, "DASHED"), "A-GLAZ": (4, "CONTINUOUS"),
    "A-DOOR": (3, "CONTINUOUS"), "A-FLOR-OTLN": (7, "CONTINUOUS"), "A-AREA": (9, "CONTINUOUS"),
    "A-FURN": (8, "CONTINUOUS"), "A-FURN-NEW": (5, "CONTINUOUS"), "A-CASE": (8, "CONTINUOUS"), "A-FLOR-PATT": (9, "CONTINUOUS"),
    "A-LITE": (2, "CONTINUOUS"), "A-PLNT": (3, "CONTINUOUS"),
    "A-ANNO-TEXT": (7, "CONTINUOUS"), "A-ANNO-DIMS": (7, "CONTINUOUS"),
}
DEFAULT_ACC = ("Accuracy about +/-0.1 m from a phone scan. Not a survey. "
               "Tape-measure anything that has to fit before you buy or build.")


def clean(t):
    """One line of DXF-safe text. A newline inside a value would let a label inject DXF entities."""
    t = " ".join(str(t).split())
    t = t.replace("±", "+/-").replace("²", "2").replace("·", "-").replace("×", "x")
    return t.encode("cp1252", "replace").decode("cp1252")


class DXF:
    def __init__(self, scale):
        self.s = scale
        self.ents = []
        self.xs, self.ys = [], []

    def P(self, x, y):  # plan metres (y south) -> drawing units (y north)
        X, Y = x * self.s, -y * self.s
        self.xs.append(X)
        self.ys.append(Y)
        return X, Y

    def add(self, *pairs):
        self.ents.append(pairs)

    def pline(self, layer, pts, closed=True):
        pts = [self.P(*p) for p in pts]
        if len(pts) < 2:
            return
        vs = []
        for X, Y in pts:
            vs += [(0, "VERTEX"), (8, layer), (10, X), (20, Y), (30, 0.0)]
        self.add((0, "POLYLINE"), (8, layer), (66, 1), (10, 0.0), (20, 0.0), (30, 0.0), (70, 1 if closed else 0),
                 *vs, (0, "SEQEND"), (8, layer))

    def line(self, layer, a, b):
        (X1, Y1), (X2, Y2) = self.P(*a), self.P(*b)
        self.add((0, "LINE"), (8, layer), (10, X1), (20, Y1), (30, 0.0), (11, X2), (21, Y2), (31, 0.0))

    def circle(self, layer, c, r):
        X, Y = self.P(*c)
        self.add((0, "CIRCLE"), (8, layer), (10, X), (20, Y), (30, 0.0), (40, r * self.s))

    def arc(self, layer, c, r, a0, a1):  # degrees, counter-clockwise in drawing space
        X, Y = self.P(*c)
        self.add((0, "ARC"), (8, layer), (10, X), (20, Y), (30, 0.0), (40, r * self.s), (50, a0 % 360), (51, a1 % 360))

    def text(self, layer, at, t, h, align="center", rot=0.0):
        t = clean(t)
        if not t:
            return
        X, Y = self.P(*at)
        hj = {"left": 0, "center": 1}[align]
        self.add((0, "TEXT"), (8, layer), (10, X), (20, Y), (30, 0.0), (40, h * self.s), (1, t),
                 (50, rot), (72, hj), (11, X), (21, Y), (31, 0.0), (73, 2 if hj else 0))

    def dumps(self, insunits, metric):
        out = []
        w = lambda c, v: out.append("%d\n%s\n" % (c, ("%.6f" % v).rstrip("0").rstrip(".") if isinstance(v, float) else v))
        xs, ys = self.xs or [0.0], self.ys or [0.0]
        w(0, "SECTION"); w(2, "HEADER")
        for k, v in (("$ACADVER", (1, "AC1009")), ("$DWGCODEPAGE", (3, "ANSI_1252")),
                     ("$INSUNITS", (70, insunits)), ("$MEASUREMENT", (70, 1 if metric else 0))):
            w(9, k); w(*v)
        w(9, "$EXTMIN"); w(10, min(xs)); w(20, min(ys)); w(30, 0.0)
        w(9, "$EXTMAX"); w(10, max(xs)); w(20, max(ys)); w(30, 0.0)
        w(0, "ENDSEC")
        w(0, "SECTION"); w(2, "TABLES")
        w(0, "TABLE"); w(2, "LTYPE"); w(70, 2)
        for name, desc, pat in (("CONTINUOUS", "Solid line", []), ("DASHED", "__ __ __", [0.4, -0.2])):
            w(0, "LTYPE"); w(2, name); w(70, 0); w(3, desc); w(72, 65); w(73, len(pat))
            w(40, float(sum(abs(x) for x in pat) * self.s))
            for x in pat:
                w(49, float(x * self.s))
        w(0, "ENDTAB")
        w(0, "TABLE"); w(2, "LAYER"); w(70, len(LAYERS))
        for name, (col, lt) in LAYERS.items():
            w(0, "LAYER"); w(2, name); w(70, 0); w(62, col); w(6, lt)
        w(0, "ENDTAB")
        w(0, "ENDSEC")
        w(0, "SECTION"); w(2, "ENTITIES")
        for e in self.ents:
            for c, v in e:
                w(c, v)
        w(0, "ENDSEC"); w(0, "EOF")
        return "".join(out)


def rect(cx, cy, w, h, f):
    """Corners of a w (across) x h (depth) rectangle centred at (cx, cy), local +y along facing f."""
    fx, fy = f
    n = math.hypot(fx, fy) or 1
    fx, fy = fx / n, fy / n
    ax, ay = -fy, fx  # across
    return [(cx + sx * ax * w / 2 + sy * fx * h / 2, cy + sx * ay * w / 2 + sy * fy * h / 2)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def build(scene, units="mm"):
    scale, insunits, uname = UNITS[units]
    d = DXF(scale)
    g = lambda k: scene.get(k) if isinstance(scene.get(k), list) else []
    meta = scene.get("meta") or {}
    floors = g("floors")

    # floors: the largest is the shell, the rest are rooms
    shell = max(floors, key=lambda f: area(f["p"]))["p"] if floors else None
    for f in floors:
        d.pline("A-FLOR-OTLN" if f["p"] is shell else "A-AREA", f["p"])
    # prisms, classified by the same rule as the 2D plan
    layer_of = {"overhead": "A-OVHD", "demo": "A-WALL-DEMO", "opt": "A-WALL-OPT", "led": "A-LITE", "glass": "A-GLAZ",
                "new": "A-WALL-NEW", "newfurn": "A-FURN-NEW", "wall": "A-WALL", "tall": "A-CASE", "rug": "A-FLOR-PATT", "furn": "A-FURN"}
    for pr in g("prisms"):
        c = classify(pr)
        if c:
            d.pline(layer_of[c], pr["p"])
    for c in g("cyl"):
        d.circle("A-WALL", (c["x"], c["y"]), c["r"])
    for gl in g("glass"):
        a, b, t = gl["a"], gl["b"], gl.get("t", 0.08)
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n * t / 2, dx / n * t / 2
        lay = {"new": "A-WALL-NEW", "demo": "A-WALL-DEMO", "opt": "A-WALL-OPT"}.get(gl.get("s"), "A-GLAZ")
        d.pline(lay, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)])
    # doors: leaf drawn open along sw, swing arc from the closed tip o to the open tip e
    for dr in g("doors"):
        h, o, sw = dr["h"], dr["o"], dr["sw"]
        L = math.hypot(o[0] - h[0], o[1] - h[1])
        sn = math.hypot(*sw) or 1
        e = (h[0] + sw[0] / sn * L, h[1] + sw[1] / sn * L)
        lay = {"demo": "A-WALL-DEMO", "opt": "A-WALL-OPT"}.get(dr.get("s"), "A-DOOR")
        d.line(lay, h, e)
        ang = lambda q: math.degrees(math.atan2(-(q[1] - h[1]), q[0] - h[0]))  # y flipped
        a0, a1 = ang(o), ang(e)
        if (a1 - a0) % 360 > 180:
            a0, a1 = a1, a0
        if L > 0:
            d.arc(lay, h, L, a0, a1)
    # furniture
    for dk in g("desks") + g("tables"):
        x1, y1, x2, y2 = dk["r"]
        d.pline("A-FURN", [(x1, y1), (x2, y1), (x2, y2), (x1, y2)])
    for r in g("rounds"):
        d.circle("A-FURN", (r["x"], r["y"]), r["r"])
    for key, size in (("chairs", 0.5), ("bistro", 0.4), ("lounges", 0.8), ("armchairs", 0.8)):
        for c in g(key):
            d.pline("A-FURN", rect(c["x"], c["y"], size, size, c.get("f", [0, 1])))
    for mo in g("monitors"):
        d.pline("A-FURN", rect(mo["x"], mo["y"], 0.5, 0.04, mo.get("f", [0, 1])))
    for sc in g("screens"):
        d.line("A-FURN", sc["a"], sc["b"])
    for pl in g("plants"):
        d.circle("A-PLNT", (pl["x"], pl["y"]), 0.2)
    # labels: name, subtitle, and the room's area once, in the same clear spot as the 2D plan
    for lb in place_labels(scene):
        x, y, ar = lb["x"], lb["y"], lb["area"]
        d.text("A-ANNO-TEXT", (x, y), lb["t"].upper(), 0.22)
        yy = y + 0.3
        if lb["s"]:
            d.text("A-ANNO-TEXT", (x, yy), lb["s"], 0.14)
            yy += 0.24
        if ar:
            d.text("A-ANNO-TEXT", (x, yy), "%d sq ft" % round(ar * SQFT) if lb["short"] else "%.1f m2 - %d sq ft" % (ar, round(ar * SQFT)), 0.14)

    # overall dimension strings and title block, from the floor extents
    pts = [p for f in floors for p in f["p"]] or [p for pr in g("prisms") for p in pr["p"]]
    if pts:
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        ty, lx = y0 - 0.8, x0 - 0.8
        d.line("A-ANNO-DIMS", (x0, ty), (x1, ty))
        d.line("A-ANNO-DIMS", (lx, y0), (lx, y1))
        for xx in (x0, x1):
            d.line("A-ANNO-DIMS", (xx, ty - 0.15), (xx, ty + 0.15))
            d.line("A-ANNO-DIMS", (xx - 0.1, ty + 0.1), (xx + 0.1, ty - 0.1))
        for yy in (y0, y1):
            d.line("A-ANNO-DIMS", (lx - 0.15, yy), (lx + 0.15, yy))
            d.line("A-ANNO-DIMS", (lx - 0.1, yy + 0.1), (lx + 0.1, yy - 0.1))
        d.text("A-ANNO-DIMS", ((x0 + x1) / 2, ty - 0.25), dim_text(x1 - x0), 0.2)
        d.text("A-ANNO-DIMS", (lx - 0.25, (y0 + y1) / 2), dim_text(y1 - y0), 0.2, rot=90)
        d.text("A-ANNO-TEXT", (x0, y0 - 1.8), meta.get("title", "Floor plan"), 0.4, "left")
        acc = clean(meta.get("accuracy") or DEFAULT_ACC)
        d.text("A-ANNO-TEXT", (x0, y1 + 1.0), acc, 0.18, "left")
        d.text("A-ANNO-TEXT", (x0, y1 + 1.4), "Units: %s. North is up. Exported by fitout from scene.json." % uname,
               0.18, "left")
    return d.dumps(insunits, units in ("mm", "m")), d


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene")
    ap.add_argument("out")
    ap.add_argument("--units", choices=sorted(UNITS), default="mm")
    a = ap.parse_args()
    scene = load_scene(a.scene, "plan_dxf")
    try:
        txt, d = build(scene, a.units)
    except BAD_SCENE as e:
        bad_scene("plan_dxf", e)

    with open(a.out, "w", encoding="cp1252", newline="\r\n") as fh:
        fh.write(txt)
    print("wrote %s: %d entities, units %s" % (a.out, len(d.ents), UNITS[a.units][2]))


if __name__ == "__main__":
    main()
