#!/usr/bin/env python3
"""plan_svg.py - render a fitout scene.json as a dimensioned 2D floor plan (SVG).

Usage:
    python3 tools/plan_svg.py <scene.json> <out.svg> [--html out.html] [--px-per-m 44]

Plan coordinates: x = metres east, y = metres SOUTH (SVG y-down, no flip). Lengths in metres.

Scene keys read (all optional, missing = []):
    floors   {p, c}                 filled polygons (c at modest opacity); the largest is the shell
    prisms   {p, z0, z1, m, k, s}   walls / columns / shafts solid dark; z1<1.3 furniture light grey;
                                    z0>=2.0 overhead -> thin dashed outline; k/m 'slab' skipped;
                                    s='new' blue at any height, 'demo' red dashed, 'opt' grey dashed;
                                    k='glass' light blue, k='led' thin yellow line
    cyl      {x, y, r}              columns (filled circles)
    glass    {a, b, t, s}           thin double line, light-blue fill (blue / red dashed / grey dashed by s)
    doors    {h, o, sw, s}          leaf drawn 90 deg open from hinge h, quarter arc from jamb o (coloured by s)
    desks / tables {r:[x1,y1,x2,y2], rad}, rounds {x,y,r}, chairs / lounges / armchairs / bistro
             {x,y,f}, monitors {x,y,f}, plants {x,y,s}, screens {a,b,d}   quiet grey furniture
    labels   {x, y, t, s}           bold caps name + small second line (+ area if inside a room floor)
    meta     {title, accuracy, north}
Also drawn: extent dimension strings (top + left, metres and feet-inches), scale bar, north arrow.
Ignored: ceil, pots, cylm, mirrors, paint, logo, views, ... (3D-only).
"""
import argparse
import html
import json
import math
import re
import sys

INK = "#1c1c1c"
STATE = {"new": ("#dbeafe", "#3b82f6", 1.2, None), "demo": ("#fbd5d6", "#e5484d", 1.0, "4 3"),
         "opt": ("#f0f0f0", "#8a8a8a", 1.0, "4 3")}   # glass by state: fill, stroke, width, dash


def colour(c, default):
    """Scene colours go into SVG attributes: accept #rgb / #rrggbb(aa) only."""
    c = str(c or "")
    return c if re.fullmatch(r"#[0-9a-fA-F]{3,8}", c) else default


def load_scene(path, tool):
    """Read a scene.json with a plain error instead of a traceback."""
    try:
        with open(path, encoding="utf-8") as fh:
            scene = json.load(fh)
    except OSError as e:
        sys.exit(f"{tool}: cannot read {path} ({e.strerror})")
    except ValueError as e:
        sys.exit(f"{tool}: {path} is not valid JSON ({e})")
    if not isinstance(scene, dict):
        sys.exit(f"{tool}: {path} must hold one JSON object")
    return scene


BAD_SCENE = (TypeError, ValueError, KeyError, IndexError, AttributeError, ZeroDivisionError)


def bad_scene(tool, e):
    sys.exit(f"{tool}: scene.json has a missing or wrong-type field ({type(e).__name__}: {e}); see schema/scene.md")


def num(v, default=0.0):
    try:
        v = float(v)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default
FONT = "Helvetica, Arial, sans-serif"
SQFT = 10.7639


def ftin(m):
    inches = round(m / 0.0254)
    return "%d'-%d\"" % (inches // 12, inches % 12)


def dim_text(m):
    return "%.2f m · %s" % (m, ftin(m))


def area(poly):
    s = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def inside(pt, poly):
    x, y = pt
    c = False
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def classify(pr):
    """What a prism is on a plan: None (skip), overhead, demo, opt, led, glass, new, newfurn, wall, tall, rug or furn.
    new = a wall to build (full height, or a framed pony wall); newfurn = new millwork or counters below 1.3 m.
    One rule, shared by the SVG plan, the DXF export and the quantity takeoff, so they never disagree."""
    k, m, s = pr.get("k"), pr.get("m"), pr.get("s")
    if k == "slab" or m == "slab":
        return None
    z0, z1 = pr.get("z0", 0), pr.get("z1", 0)
    if z0 >= 2.0:
        return "overhead"
    if s in ("demo", "opt"):
        return s
    if k in ("led", "glass"):
        return k
    if s == "new":
        return "new" if z1 >= 1.3 or k in ("arch", "tall") else "newfurn"
    if k == "arch":
        return "wall"
    if k == "tall":
        return "tall"
    if z1 < 0.05:
        return "rug"
    if z1 < 1.3 or k == "furn":
        return "furn"
    return "wall"


def _obstacles(scene, ppm=44.0):
    """Everything a room name should not sit on, as polygons in metres: furniture, walls (kept, new, to remove,
    optional), glass, screens, monitors, columns, plants and door swings. Mirrors what render() draws."""
    g = lambda k: scene.get(k) or []
    out = []

    def circ(cx, cy, r):
        out.append([(cx + r * math.cos(i * math.pi / 8), cy + r * math.sin(i * math.pi / 8)) for i in range(16)])

    def rot(cx, cy, w, h, f):  # same footprint as the drawn chair: local +y along f
        fx, fy = f
        n = math.hypot(fx, fy) or 1
        fx, fy = fx / n, fy / n
        ux, uy, vx, vy = fy * w / 2, -fx * w / 2, fx * h / 2, fy * h / 2
        out.append([(cx + ux + vx, cy + uy + vy), (cx - ux + vx, cy - uy + vy), (cx - ux - vx, cy - uy - vy), (cx + ux - vx, cy + uy - vy)])

    def band(a, b, t):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n * t / 2, dx / n * t / 2
        out.append([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)])

    for pr in g("prisms"):
        if classify(pr) not in (None, "overhead", "rug"):
            out.append([tuple(q[:2]) for q in pr["p"]])
    for key in ("desks", "tables"):
        for d in g(key):
            x1, y1, x2, y2 = d["r"]
            out.append([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])
    for r in g("rounds"):
        circ(r["x"], r["y"], r["r"])
    for key, size in (("chairs", 0.5), ("bistro", 0.4), ("lounges", 0.8), ("armchairs", 0.8)):
        for c in g(key):
            rot(c["x"], c["y"], size, size, c.get("f", [0, 1]))
    for mo in g("monitors"):
        rot(mo["x"], mo["y"], 0.5, 0.04, mo.get("f", [0, 1]))
    for pl in g("plants"):
        circ(pl["x"], pl["y"], 0.2)
    for c in g("cyl"):
        circ(c["x"], c["y"], max(c["r"], 2 / ppm))
    for sc in g("screens"):
        band(sc["a"], sc["b"], max(sc.get("d", 0.05), 1.5 / ppm))
    for gl in g("glass"):
        band(gl["a"], gl["b"], gl.get("t", 0.08))
    for d in g("doors"):  # the swing, as a fan from the hinge
        h, o, sw = d["h"], d["o"], d["sw"]
        L = math.hypot(o[0] - h[0], o[1] - h[1])
        a0 = math.atan2(o[1] - h[1], o[0] - h[0])
        da = (math.atan2(sw[1], sw[0]) - a0 + math.pi) % (2 * math.pi) - math.pi
        out.append([tuple(h)] + [(h[0] + L * math.cos(a0 + da * i / 8), h[1] + L * math.sin(a0 + da * i / 8)) for i in range(9)])
    return out


def _spans(p, y):
    """x-intervals of polygon p on the horizontal line at height y (even-odd rule)."""
    xs, n = [], len(p)
    for i in range(n):
        (x1, y1), (x2, y2) = p[i][:2], p[(i + 1) % n][:2]
        if (y1 <= y < y2) or (y2 <= y < y1):
            xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    xs.sort()
    return zip(xs[0::2], xs[1::2])


# Helvetica / Arial advance widths in 1/1000 em (the two share metrics), for sizing label boxes to the text as
# drawn: printable ASCII from the space, regular then bold. Anything else counts 0.6 em, CJK and wider 1 em.
_HELV = [int(w) for w in (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 "
    "584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 "
    "667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 "
    "278 556 500 722 500 500 500 334 260 334 584").split()]
_HELV_B = [int(w) for w in (
    "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 "
    "584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 "
    "667 667 611 333 278 333 584 556 333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 "
    "333 611 556 778 556 556 500 389 280 389 584").split()]
_HELV_X = {"·": 278, "²": 333, "³": 333, "°": 400, "×": 584, "–": 556, "—": 1000, "’": 222, "é": 556, "è": 556}


def text_w(s, size, bold=False):
    """Width in px of s set in Helvetica/Arial at size px: the label boxes are measured, not guessed."""
    tab, em = (_HELV_B if bold else _HELV), 0
    for ch in str(s):
        o = ord(ch)
        em += tab[o - 32] if 32 <= o < 127 else _HELV_X.get(ch, 1000 if o >= 0x2E80 else 600)
    return em * size / 1000.0


LABEL_REACH = 4.0  # how far (m) a room name may move to get clear
LABEL_COST = (400.0, 25.0, 40.0, 10.0)  # per 5 cm cell outside its room, per cell covered, per metre moved, for "sq ft" only


def _label_grid(scene, ppm=44.0, margin=7.0):
    """The plan as a grid of 5 cm cells: occ (1 where something is drawn) and room (index of the smallest
    floor polygon holding the cell centre, -1 for none)."""
    floors = [f for f in (scene.get("floors") or []) if len(f.get("p") or []) >= 3]
    labels = scene.get("labels") or []
    xs = [q[0] for f in floors for q in f["p"]] + [num(l.get("x")) for l in labels] or [0.0]
    ys = [q[1] for f in floors for q in f["p"]] + [num(l.get("y")) for l in labels] or [0.0]
    X0, Y0, X1, Y1 = min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin
    C = max(0.05, math.sqrt((X1 - X0) * (Y1 - Y0) / 3e6))  # coarser only on very large sites
    W, H = int((X1 - X0) / C) + 1, int((Y1 - Y0) / C) + 1
    occ, room = bytearray(W * H), [-1] * (W * H)

    def fill(p, arr, val, cover):
        """cover=True marks every cell the shape touches (obstacles); else cells whose centre is inside (rooms)."""
        py = [q[1] for q in p]
        for j in range(max(0, int((min(py) - Y0) / C)), min(H - 1, int((max(py) - Y0) / C)) + 1):
            yc = Y0 + (j + 0.5) * C
            for y in ((yc - C * 0.45, yc, yc + C * 0.45) if cover else (yc,)):
                for a, b in _spans(p, y):
                    if cover:
                        i0, i1 = int((a - X0) / C), int((b - X0) / C)
                    else:
                        i0, i1 = math.ceil((a - X0) / C - 0.5), math.floor((b - X0) / C - 0.5)
                    i0, i1 = max(0, i0), min(W - 1, i1)
                    if i1 >= i0:
                        arr[j * W + i0:j * W + i1 + 1] = (b"\x01" if cover else [val]) * (i1 - i0 + 1)

    for k in sorted(range(len(floors)), key=lambda k: -area(floors[k]["p"])):  # smallest room wins a cell
        fill(floors[k]["p"], room, k, False)
    for p in _obstacles(scene, ppm):
        fill(p, occ, 1, True)
    return {"X0": X0, "Y0": Y0, "C": C, "W": W, "H": H, "occ": occ, "room": room, "floors": floors}


def place_labels(scene, ppm=44.0):
    """Where each label sits, nudged clear of furniture, walls, glass, door swings and the labels already placed,
    without leaving its own room. Each candidate spot within LABEL_REACH costs what it covers plus how far it
    moved (LABEL_COST), so a label stays put when it is clear and takes the nearest good spot when it is not.
    A label with "pin": true stays where it is. Shared by the SVG plan and the DXF so both agree. Returns one
    dict per label: x, y (title baseline), t, s, area (m², or None), short (show the area as sq ft only, when
    that is what fits) and clear (False when nothing in reach was clear: pin it, move it, or shorten its note)."""
    labels = scene.get("labels") or []
    if not labels:
        return []
    G = _label_grid(scene, ppm, LABEL_REACH + 3.0)
    X0, Y0, C, W, H, occ, room, floors = (G[k] for k in ("X0", "Y0", "C", "W", "H", "occ", "room", "floors"))
    shell = max(floors, key=lambda f: area(f["p"]))["p"] if floors else None
    w_out, w_hit, w_move, w_short = LABEL_COST
    K = int(LABEL_REACH / C)
    offs = sorted((math.hypot(i, j) * C * w_move, i, j) for i in range(-K, K + 1) for j in range(-K, K + 1) if i * i + j * j <= K * K)
    out, used = [], set()
    for lb in labels:
        x, y = num(lb.get("x")), num(lb.get("y"))
        t, s = str(lb.get("t", "")), str(lb.get("s") or "")
        cand = [f["p"] for f in floors if (f["p"] is not shell or len(floors) == 1) and inside((x, y), f["p"])]
        rm = min(cand, key=area) if cand else None
        ar = area(rm) if rm is not None and id(rm) not in used else None
        if rm is not None:
            used.add(id(rm))
        rid = room[int((y - Y0) / C) * W + int((x - X0) / C)]
        ax, ay = int((x - X0) / C), int((y - Y0) / C)
        best = None
        for short in ((False, True) if ar else (False,)):
            notes = ([s] if s else []) + (["%d sq ft%s" % (round(ar * SQFT), "" if short else " · %.1f m²" % ar)] if ar else [])
            # one box per line, as drawn (11 px bold name, 8.5 px notes at +13, +24), with the 1.5 px white halo
            # and a hair of clearance, so a short name can sit above a chair its longer note clears
            lines = [(text_w(t, 11, True) + 10, -11.0, 4.0)] + [(text_w(q, 8.5) + 10, 13 + 11 * k - 8.5, 13 + 11 * k + 3.5) for k, q in enumerate(notes)]

            rects = [(round(-lw / 2 / ppm / C), round(t0 / ppm / C), max(1, round(lw / ppm / C)), max(1, round((t1 - t0) / ppm / C))) for lw, t0, t1 in lines]
            mi, mj = min(r[0] for r in rects), min(r[1] for r in rects)
            Mi, Mj = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
            # summed-area tables of "outside its room" and "covered" over the reachable window
            wi0, wj0, WW, WH = ax - K + mi, ay - K + mj, 2 * K + Mi - mi + 1, 2 * K + Mj - mj + 1
            So, Sh = [0] * ((WW + 1) * (WH + 1)), [0] * ((WW + 1) * (WH + 1))
            for jj in range(WH):
                gj, ro, rh = wj0 + jj, 0, 0
                r0, r1 = jj * (WW + 1), (jj + 1) * (WW + 1)
                for ii in range(WW):
                    gi = wi0 + ii
                    if 0 <= gi < W and 0 <= gj < H:
                        c = gj * W + gi
                        ro += rid >= 0 and room[c] != rid
                        rh += occ[c]
                    else:
                        ro += 1
                    So[r1 + ii + 1] = So[r0 + ii + 1] + ro
                    Sh[r1 + ii + 1] = Sh[r0 + ii + 1] + rh
            for mv, di, dj in (((0.0, 0, 0),) if lb.get("pin") else offs):
                if best is not None and mv + (w_short if short else 0) >= best[0]:
                    break  # every spot from here on costs more just to reach
                o = h = 0
                for ri, rj, rw, rh_ in rects:
                    i0, j0 = K + di + ri - mi, K + dj + rj - mj
                    a_, b_, c_, d_ = j0 * (WW + 1) + i0, j0 * (WW + 1) + i0 + rw, (j0 + rh_) * (WW + 1) + i0, (j0 + rh_) * (WW + 1) + i0 + rw
                    o += So[d_] - So[b_] - So[c_] + So[a_]
                    h += Sh[d_] - Sh[b_] - Sh[c_] + Sh[a_]
                cost = o * w_out + h * w_hit + mv + (w_short if short else 0)
                if best is None or cost < best[0]:
                    best = (cost, di, dj, short, rects, o + h == 0)
        cost, di, dj, short, rects, clear = best
        out.append({"x": x + di * C, "y": y + dj * C, "t": t, "s": s, "area": ar, "short": short, "clear": clear})
        for ri, rj, rw, rh_ in rects:  # the next label keeps clear of this one
            i0, i1 = max(0, ax + di + ri), min(W, ax + di + ri + rw)
            for j in range(max(0, ay + dj + rj), min(H, ay + dj + rj + rh_)):
                if i1 > i0:
                    occ[j * W + i0:j * W + i1] = b"\x01" * (i1 - i0)
    return out


def render(scene, ppm=44.0):
    g = lambda k: scene.get(k) or []
    meta = scene.get("meta") or {}
    floors, prisms = g("floors"), g("prisms")
    out = []  # drawing layers, in px
    walls_pts = []

    def P(x, y):
        return (x * ppm, y * ppm)

    def poly(pts, fill="none", stroke="none", sw=1.0, dash=None, op=None):
        d = " ".join("%.1f,%.1f" % P(*p) for p in pts)
        a = ' fill="%s" stroke="%s" stroke-width="%.2f" stroke-linejoin="round"' % (fill, stroke, sw)
        if dash:
            a += ' stroke-dasharray="%s"' % dash
        if op is not None:
            a += ' fill-opacity="%.2f"' % op
        return "<polygon points=\"%s\"%s/>" % (d, a)

    def line(a, b, stroke=INK, sw=1.0, dash=None):
        x1, y1 = P(*a)
        x2, y2 = P(*b)
        d = ' stroke-dasharray="%s"' % dash if dash else ""
        return '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%.2f"%s/>' % (
            x1, y1, x2, y2, stroke, sw, d)

    def text(x, y, t, size=11, weight="normal", anchor="middle", fill=INK, rot=None, halo=False):
        tr = ' transform="rotate(%d %.1f %.1f)"' % (rot, x, y) if rot else ""
        h = ' stroke="#fff" stroke-width="3" paint-order="stroke" stroke-linejoin="round"' if halo else ""
        return '<text x="%.1f" y="%.1f" font-size="%s" font-weight="%s" text-anchor="%s" fill="%s"%s%s>%s</text>' % (
            x, y, size, weight, anchor, fill, h, tr, html.escape(str(t)))

    def rot_rect(cx, cy, w, h, f, fill, stroke, sw=0.8, rx=0.04):
        # rectangle w (across) x h (depth) centred, rotated so local +y points along facing f
        ang = math.degrees(math.atan2(f[1], f[0])) - 90
        X, Y = P(cx, cy)
        return ('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" '
                'stroke-width="%.2f" transform="rotate(%.1f %.1f %.1f)"/>' % (
                    X - w * ppm / 2, Y - h * ppm / 2, w * ppm, h * ppm, rx * ppm, fill, stroke, sw, ang, X, Y))

    # ---- floors (largest = shell) ----
    for f in floors:
        out.append(poly(f["p"], fill=colour(f.get("c"), "#f4f4f2"), op=0.7))
    # ---- prisms: low furniture first, walls after ----
    low, wall = [], []
    for pr in prisms:
        c, p = classify(pr), pr["p"]
        if c is None:
            continue
        if c == "overhead":
            low.append(poly(p, stroke="#9a9a9a", sw=0.6, dash="3 2"))
        elif c == "demo":
            wall.append(poly(p, fill="#fbd5d6", stroke="#e5484d", sw=1.0, dash="4 3", op=0.8))
        elif c == "opt":
            wall.append(poly(p, stroke="#8a8a8a", sw=1.0, dash="4 3", fill="#f0f0f0", op=0.5))
        elif c == "led":
            low.append(poly(p, fill="#f5c400", stroke="#d9a900", sw=0.5))
        elif c == "glass":
            low.append(poly(p, fill="#cfe6f7", stroke="#5aa0d0", sw=0.7))
        elif c == "new":
            wall.append(poly(p, fill="#3b82f6", stroke="#3b82f6", sw=0.5))
            walls_pts += p
        elif c == "newfurn":
            low.append(poly(p, fill="#dbeafe", stroke="#3b82f6", sw=0.9))
        elif c == "tall":
            low.append(poly(p, fill="#b9b9b9", stroke="#777", sw=0.6))
        elif c == "rug":
            low.insert(0, poly(p, fill="#ececec", op=0.6))  # rugs / paint, under everything
        elif c == "furn":
            low.append(poly(p, fill="#e4e4e4", stroke="#8c8c8c", sw=0.7))
        else:  # wall
            wall.append(poly(p, fill=INK, stroke=INK, sw=0.5))
            walls_pts += p
    out += low
    # ---- furniture (quiet) ----
    fs, fk = "#f6f6f6", "#9a9a9a"
    for d in g("desks"):
        x1, y1, x2, y2 = d["r"]
        out.append(poly([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], fill=fs, stroke=fk, sw=0.7))
    for t in g("tables"):
        x1, y1, x2, y2 = t["r"]
        r = (t.get("rad") or 0) * ppm
        X, Y = P(x1, y1)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" stroke-width="0.7"/>'
                   % (X, Y, (x2 - x1) * ppm, (y2 - y1) * ppm, r, fs, fk))
    for r in g("rounds"):
        X, Y = P(r["x"], r["y"])
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="%s" stroke-width="0.7"/>' % (X, Y, r["r"] * ppm, fs, fk))
    for key, size in (("chairs", 0.5), ("bistro", 0.4), ("lounges", 0.8), ("armchairs", 0.8)):
        for c in g(key):
            out.append(rot_rect(c["x"], c["y"], size, size, c.get("f", [0, 1]), fs, fk))
            if size > 0.7:  # backrest line on the side opposite the facing direction
                fx, fy = c.get("f", [0, 1])
                n = math.hypot(fx, fy) or 1
                bx, by = c["x"] - fx / n * size * 0.42, c["y"] - fy / n * size * 0.42
                px, py = -fy / n * size * 0.45, fx / n * size * 0.45
                out.append(line((bx - px, by - py), (bx + px, by + py), fk, 1.6))
    for mo in g("monitors"):
        fx, fy = mo.get("f", [0, 1])
        out.append(rot_rect(mo["x"], mo["y"], 0.5, 0.04, [fx, fy], "#bbb", "#888", 0.5, 0))
    for pl in g("plants"):
        X, Y = P(pl["x"], pl["y"])
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#e3eddc" stroke="#9db58f" stroke-width="0.7"/>' % (X, Y, 0.2 * ppm))
    for sc in g("screens"):
        out.append(line(sc["a"], sc["b"], "#777", max(1.5, sc.get("d", 0.05) * ppm)))
    for gl in g("glass"):
        a, b, t = gl["a"], gl["b"], gl.get("t", 0.08)
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n * t / 2, dx / n * t / 2
        fill, stroke, sw, dash = STATE.get(gl.get("s"), ("#cfe6f7", "#3b8fd0", 0.8, None))
        out.append(poly([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)],
                        fill=fill, stroke=stroke, sw=sw, dash=dash))
    out += [w for w in wall if w]
    for c in g("cyl"):
        X, Y = P(c["x"], c["y"])
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (X, Y, max(c["r"] * ppm, 2), INK))
        walls_pts.append((c["x"], c["y"]))
    # ---- doors ----
    for d in g("doors"):
        h, o, sw = d["h"], d["o"], d["sw"]
        L = math.hypot(o[0] - h[0], o[1] - h[1])
        sn = math.hypot(*sw) or 1
        e = (h[0] + sw[0] / sn * L, h[1] + sw[1] / sn * L)
        a = (o[0] - h[0], o[1] - h[1])
        sweep = 1 if a[0] * sw[1] - a[1] * sw[0] > 0 else 0
        ox, oy, ex, ey = (*P(*o), *P(*e))
        leaf = {"new": "#3b82f6", "demo": "#e5484d", "opt": "#8a8a8a"}.get(d.get("s"), "#333")
        out.append('<path d="M%.1f,%.1f A%.1f,%.1f 0 0 %d %.1f,%.1f" fill="none" stroke="%s" stroke-width="0.7" stroke-dasharray="2 2"/>'
                   % (ox, oy, L * ppm, L * ppm, sweep, ex, ey, "#555" if leaf == "#333" else leaf))
        out.append(line(h, e, leaf, 1.4, "4 3" if d.get("s") in ("demo", "opt") else None))
    # ---- extents ----
    fpts = [p for f in floors for p in f["p"]]
    allpts = fpts + walls_pts or [(0, 0), (10, 10)]
    fx0, fx1 = min(p[0] for p in fpts or allpts), max(p[0] for p in fpts or allpts)
    fy0, fy1 = min(p[1] for p in fpts or allpts), max(p[1] for p in fpts or allpts)
    ex0, ex1 = min(p[0] for p in allpts), max(p[0] for p in allpts)
    ey0, ey1 = min(p[1] for p in allpts), max(p[1] for p in allpts)
    # ---- labels: name, note, and the room's area once, each nudged clear of furniture ----
    for lb in place_labels(scene, ppm):
        X, Y = P(lb["x"], lb["y"])
        out.append(text(X, Y, lb["t"], 11, "bold", halo=True))
        yy = Y + 13
        if lb["s"]:
            out.append(text(X, yy, lb["s"], 8.5, fill="#555", halo=True))
            yy += 11
        if lb["area"]:
            ar = lb["area"]
            out.append(text(X, yy, "%d sq ft" % round(ar * SQFT) if lb["short"] else "%d sq ft · %.1f m²" % (round(ar * SQFT), ar),
                            8.5, fill="#555", halo=True))

    # ---- dimension strings ----
    def dim_h(x0, x1, ypx, label):
        a, b = x0 * ppm, x1 * ppm
        s = ['<g stroke="#333" stroke-width="0.8" fill="none">',
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (a, ypx, b, ypx),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (a, ypx - 6, a, ypx + 6),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (b, ypx - 6, b, ypx + 6),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (a - 3, ypx + 3, a + 3, ypx - 3),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (b - 3, ypx + 3, b + 3, ypx - 3), "</g>"]
        return "".join(s) + text((a + b) / 2, ypx - 6, label, 10.5, "bold")

    def dim_v(y0, y1, xpx, label):
        a, b = y0 * ppm, y1 * ppm
        s = ['<g stroke="#333" stroke-width="0.8" fill="none">',
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (xpx, a, xpx, b),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (xpx - 6, a, xpx + 6, a),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (xpx - 6, b, xpx + 6, b),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (xpx - 3, a + 3, xpx + 3, a - 3),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (xpx - 3, b + 3, xpx + 3, b - 3), "</g>"]
        return "".join(s) + text(xpx - 7, (a + b) / 2, label, 10.5, "bold", rot=-90)

    top_y = ey0 * ppm - 26
    left_x = ex0 * ppm - 26
    out.append(dim_h(fx0, fx1, top_y, dim_text(fx1 - fx0)))
    out.append(dim_v(fy0, fy1, left_x, dim_text(fy1 - fy0)))
    # ---- viewbox: content + margins; header/footer ----
    mx, top, bot = 70, 70, 100
    vx0, vy0 = ex0 * ppm - mx, ey0 * ppm - top - 30
    vw = (ex1 - ex0) * ppm + 2 * mx
    vh = (ey1 - ey0) * ppm + top + 30 + bot
    # a small room must not clip its own title or accuracy line: widen the box to fit them
    # (Helvetica averages ~0.6 em per character bold, ~0.55 em regular; err wide)
    title = str(meta.get("title") or "Floor plan")
    acc = str(meta.get("accuracy") or "") or "Accuracy about ±0.1 m from a phone scan. Tape-measure anything that has to fit before you buy or build."
    vw = max(vw, 2 * mx + 0.62 * 20 * len(title), 2 * mx + 0.56 * 10 * len(acc))
    # scale bar at bottom-left, north arrow top-right
    sy = ey1 * ppm + 40
    sx = ex0 * ppm
    bar = ['<g font-size="9.5">']
    for a, b, col in ((0, 1, INK), (1, 5, "#fff")):
        bar.append('<rect x="%.1f" y="%.1f" width="%.1f" height="6" fill="%s" stroke="%s" stroke-width="0.8"/>'
                   % (sx + a * ppm, sy, (b - a) * ppm, col, INK))
    for v in (0, 1, 5):
        bar.append(text(sx + v * ppm, sy + 19, "%d%s" % (v, " m" if v == 5 else ""), 9.5))
    bar.append("</g>")
    out += bar
    nx, ny = ex1 * ppm - 20, ey0 * ppm - 10
    na = num(meta.get("north"))
    out.append('<g transform="translate(%.1f %.1f) rotate(%.1f)"><path d="M0,-20 L7,10 L0,5 L-7,10 Z" fill="%s"/>'
               '<text y="-25" font-size="11" font-weight="bold" text-anchor="middle">N</text></g>' % (nx, ny + 28, na, INK))
    out.append(text(vx0 + mx, vy0 + 30, title, 20, "bold", "start"))
    out.append(text(vx0 + mx, vy0 + vh - 14, acc, 10, "normal", "start", "#555"))
    body = "\n".join(out)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%.0f %.0f %.0f %.0f" width="%.0f" height="%.0f" '
            'font-family="%s"><rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" fill="#fff"/>\n%s\n</svg>\n'
            % (vx0, vy0, vw, vh, vw, vh, FONT, vx0, vy0, vw, vh, body)), (fx1 - fx0, fy1 - fy0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene")
    ap.add_argument("out")
    ap.add_argument("--html")
    ap.add_argument("--px-per-m", type=float, default=44)
    a = ap.parse_args()
    scene = load_scene(a.scene, "plan_svg")
    try:
        svg, (w, h) = render(scene, a.px_per_m)
    except BAD_SCENE as e:
        bad_scene("plan_svg", e)

    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(svg)
    if a.html:
        with open(a.html, "w", encoding="utf-8") as fh:
            fh.write('<!doctype html><meta charset="utf-8"><title>%s</title>'
                     '<body style="margin:0;background:#fff">%s</body>' % (html.escape((scene.get("meta") or {}).get("title", "Plan")), svg))
    print("overall: %s x %s" % (dim_text(w), dim_text(h)))


if __name__ == "__main__":
    main()
