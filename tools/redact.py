#!/usr/bin/env python3
"""redact.py - cut a shareable slice out of a fitout scene.json.

Usage:
    python3 tools/redact.py <scene.json> <out.json> --box X0 Y0 X1 Y1
        [--rename OLD=NEW ...] [--drop-label TEXT ...]
        [--title T] [--caption C] [--note N] [--no-seal]

A whole-floor plan says a lot about a business: where the entrance is, which room holds what,
how people move. To show the work without showing the floor, share a slice. Everything outside
the box goes: polygons are clipped to it (floors, walls, millwork, ceiling zones), points and
furniture outside it are dropped, glass and LED runs are cut at its edge, and doors, screens,
mirrors and paint are kept only if they sit wholly inside. Room labels outside the box go, and
--rename / --drop-label handle the ones inside that say too much (--rename also rewrites the word
in camera and ceiling-zone names). Cameras whose eye or target falls outside the box are dropped
(add your own back to "views" by hand), and the overview, top and ceiling-plan cameras are
re-aimed at the slice. Where the box cuts through
the floor, a plain wall closes the cut (--no-seal to leave it open), so the slice reads as a
space, not a section.

It only removes and renames. Check the result by eye before you share it: a label subtitle, a
note or a view name can still say more than you meant. The meta note is replaced if you pass
--note, otherwise kept as is.
"""
import argparse
import copy
import json
import math
import re
import sys

POINTS = ("chairs", "lounges", "armchairs", "bistro", "monitors", "plants", "pots", "cyl", "rounds")
RECTS = ("desks", "tables")
WHOLE_SEGS = ("screens", "mirrors", "paint")   # cut one of these and it is a different object
CUT_SEGS = ("glass",)                           # a glass run cut at the box is still glass
POLYS = ("floors", "prisms", "ceil")
EPS = 1e-9
MIN_AREA = 0.005                                # m2; slivers smaller than this are dropped
SEAL_T = 0.12                                   # thickness of the wall that closes a cut


def area(p):
    return abs(sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p)))) / 2


def clip_poly(p, box):
    """Sutherland-Hodgman against an axis-aligned box. Returns [] if nothing is left."""
    x0, y0, x1, y1 = box
    edges = ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1))   # (axis, value, keep sign)
    out = [list(map(float, v)) for v in p]
    for ax, val, sg in edges:
        if not out:
            break
        src, out = out, []
        for i, cur in enumerate(src):
            prev = src[i - 1]
            ci, pi = sg * (cur[ax] - val) >= -EPS, sg * (prev[ax] - val) >= -EPS
            if ci != pi:
                t = (val - prev[ax]) / (cur[ax] - prev[ax])
                out.append([prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])])
            if ci:
                out.append(cur)
    clean = []
    for v in out:                                   # drop repeats the clip leaves behind
        v = [round(v[0], 6), round(v[1], 6)]
        if not clean or abs(v[0] - clean[-1][0]) > 1e-6 or abs(v[1] - clean[-1][1]) > 1e-6:
            clean.append(v)
    if len(clean) > 1 and abs(clean[0][0] - clean[-1][0]) < 1e-6 and abs(clean[0][1] - clean[-1][1]) < 1e-6:
        clean.pop()
    return clean if len(clean) >= 3 and area(clean) >= MIN_AREA else []


def clip_seg(a, b, box):
    """Liang-Barsky. Returns the part of a-b inside the box, or None."""
    x0, y0, x1, y1 = box
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < EPS:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    if (t1 - t0) * math.hypot(dx, dy) < 0.05:
        return None
    return [a[0] + t0 * dx, a[1] + t0 * dy], [a[0] + t1 * dx, a[1] + t1 * dy]


def reword(text, rename):
    """Rename whole words in free text (view names, ceiling zones), matching the case they were written in."""
    for old, new in rename.items():
        new = new.partition("|")[0]

        def case(m, new=new):
            w = m.group(0)
            if w.isupper() and len(w) > 1:
                return new.upper()
            if w[:1].isupper():                     # "Studio" -> "Space B", whether NEW was given as SPACE B or Space B
                return new.title() if new.isupper() else new[:1].upper() + new[1:]
            return new.lower()
        text = re.sub(rf"\b{re.escape(old)}\b", case, text, flags=re.IGNORECASE)
    return text


def inbox(x, y, box, pad=0.0):
    return box[0] - pad <= x <= box[2] + pad and box[1] - pad <= y <= box[3] + pad


def seals(shell_before, shell_after, box, H):
    """Wall prisms along the edges of the clipped shell that the box made (not the building's own)."""
    own = list(zip(shell_before, shell_before[1:] + shell_before[:1]))

    def on(p, a, b):                                # p on segment a-b
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        if L2 < 1e-12:
            return False
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
        return -1e-6 <= t <= 1 + 1e-6 and abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / math.sqrt(L2) < 1e-4

    out = []
    for a, b in zip(shell_after, shell_after[1:] + shell_after[:1]):
        if any(on(a, p, q) and on(b, p, q) for p, q in own):   # part of the building's own edge
            continue

        cut = ((abs(a[0] - b[0]) < 1e-6 and min(abs(a[0] - box[0]), abs(a[0] - box[2])) < 1e-6) or
               (abs(a[1] - b[1]) < 1e-6 and min(abs(a[1] - box[1]), abs(a[1] - box[3])) < 1e-6))
        if not cut:
            continue
        if abs(a[0] - b[0]) < 1e-6:                 # vertical cut: wall on the inside of the box edge
            x = a[0]
            xi = x - SEAL_T if abs(x - box[2]) < 1e-6 else x + SEAL_T
            lo, hi = sorted((a[1], b[1]))
            p = [[min(x, xi), lo], [max(x, xi), lo], [max(x, xi), hi], [min(x, xi), hi]]
        else:
            y = a[1]
            yi = y - SEAL_T if abs(y - box[3]) < 1e-6 else y + SEAL_T
            lo, hi = sorted((a[0], b[0]))
            p = [[lo, min(y, yi)], [hi, min(y, yi)], [hi, max(y, yi)], [lo, max(y, yi)]]
        out.append({"p": [[round(v, 4) for v in q] for q in p], "z0": 0.0, "z1": H, "m": "wall", "k": "arch",
                    "s": None, "n": "seal"})
    return out


def reframe(views, ext, H):
    """Re-aim the bird's-eye cameras at the slice: overview from the south-east, top and ceiling plan straight down."""
    x0, y0, x1, y1 = ext
    cx, cy, d = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0)
    v = dict(views.get("overview", {}))
    v.update(pos=[round(cx + 0.38 * d, 2), round(cy + 1.05 * d, 2), round(H * 0.3 + 1.0 * d, 2)],
             tgt=[round(cx, 2), round(cy, 2), 0.0], fov=v.get("fov", 38))
    for k, dv in (("name", "Overview"), ("ceil", False), ("labels", True)):
        v.setdefault(k, dv)
    out = {"overview": v}
    for k in ("top", "rcp"):
        if k in views:
            v = dict(views[k])
            # fit the larger side in the view: height = (d/2) / tan(fov/2), plus a margin
            h = 0.62 * d / math.tan(math.radians(v.get("fov", 24)) / 2)
            v.update(pos=[round(cx, 2), round(cy + 0.05, 2), round(h, 1)], tgt=[round(cx, 2), round(cy, 2), 0.0])
            out[k] = v
    return out


def redact(scene, box, rename=None, drop_labels=(), seal=True, title=None, caption=None, note=None):
    s = copy.deepcopy(scene)
    rename = rename or {}
    H = s.get("meta", {}).get("H", 2.55)
    shell0 = max((f["p"] for f in s.get("floors", [])), key=area, default=None)

    for key in POLYS:
        kept = []
        for it in s.get(key, []):
            p = clip_poly(it["p"], box)
            if p:
                kept.append({**it, "p": p})
        s[key] = kept

    T = s.get("meta", {}).get("T", 0.6096)
    for c in s["ceil"]:                             # move each grid origin by whole tiles into the slice:
        if "o" in c and not inbox(c["o"][0], c["o"][1], box):   # same grid, no far-off coordinate
            xs, ys = [v[0] for v in c["p"]], [v[1] for v in c["p"]]
            mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            c["o"] = [round(c["o"][0] - round((c["o"][0] - mx) / T) * T, 4),
                      round(c["o"][1] - round((c["o"][1] - my) / T) * T, 4)]

    for key in POINTS:

        s[key] = [it for it in s.get(key, []) if inbox(it["x"], it["y"], box)]
    for key in RECTS:
        s[key] = [it for it in s.get(key, []) if inbox(it["r"][0], it["r"][1], box) and inbox(it["r"][2], it["r"][3], box)]
    s["cylm"] = [it for it in s.get("cylm", []) if inbox(it["c"][0], it["c"][1], box)]
    for key in WHOLE_SEGS:
        s[key] = [it for it in s.get(key, []) if inbox(*it["a"], box) and inbox(*it["b"], box)]
    for key in CUT_SEGS:
        kept = []
        for it in s.get(key, []):
            c = clip_seg(it["a"], it["b"], box)
            if c:
                kept.append({**it, "a": c[0], "b": c[1]})
        s[key] = kept
    s["doors"] = [d for d in s.get("doors", []) if inbox(*d["h"], box) and inbox(*d["o"], box)]

    led = s.get("led")
    if led:
        runs = []
        for it in (led if isinstance(led, list) else [led]):
            c = clip_seg(it["a"], it["b"], box)
            if c:
                runs.append({**{k: v for k, v in it.items() if k != "len"}, "a": c[0], "b": c[1]})
        if runs:
            s["led"] = runs if len(runs) > 1 else runs[0]
        else:
            del s["led"]

    if s.get("logo") and not inbox(s["logo"]["x"], s["logo"]["y"], box):
        del s["logo"]

    labels = []
    for lb in s.get("labels", []):
        if not inbox(lb["x"], lb["y"], box) or lb["t"] in drop_labels:
            continue
        lb = dict(lb)
        if lb["t"] in rename:
            name, bar, sub = rename[lb["t"]].partition("|")
            lb["t"] = name
            if bar:
                lb["s"] = sub

        labels.append(lb)
    s["labels"] = labels

    if seal and shell0:
        shell1 = clip_poly(shell0, box)
        if shell1:
            s["prisms"] = s["prisms"] + seals([list(map(float, v)) for v in shell0], shell1, box, H)

    views = s.get("views", {})
    kept = {k: v for k, v in views.items()
            if inbox(v["pos"][0], v["pos"][1], box) and inbox(v["tgt"][0], v["tgt"][1], box) and v["pos"][2] < 5}
    shell = max((f["p"] for f in s["floors"]), key=area, default=None)
    if shell:
        xs, ys = [v[0] for v in shell], [v[1] for v in shell]
        kept = {**reframe(views, (min(xs), min(ys), max(xs), max(ys)), H), **kept}
    for v in kept.values():
        if "name" in v:
            v["name"] = reword(v["name"], rename)
    for c in s["ceil"]:
        if "n" in c:
            c["n"] = reword(c["n"], rename)
    s["views"] = kept


    meta = s.setdefault("meta", {})
    for k, v in (("title", title), ("caption", caption), ("note", note)):
        if v is not None:
            meta[k] = v
    return s


def outside(scene, box, pad=1e-6):
    """Every plan coordinate in the scene that falls outside the box (bird's-eye cameras excluded)."""
    bad = []

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if (path == "" and k == "meta") or (path == ".views" and k in ("overview", "top", "rcp")):

                    continue
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            if len(o) == 2 and all(isinstance(v, (int, float)) for v in o) and not path.endswith((".f", ".sw", ".nv", ".n", ".fr")):
                if not inbox(o[0], o[1], box, pad):
                    bad.append((path, o))
            else:
                for i, v in enumerate(o):
                    walk(v, f"{path}[{i}]")
    walk(scene, "")
    for key in POINTS + ("logo",):
        items = scene.get(key, [])
        for i, it in enumerate(items if isinstance(items, list) else [items]):
            if not inbox(it["x"], it["y"], box, pad):
                bad.append((f".{key}[{i}]", [it["x"], it["y"]]))
    for i, lb in enumerate(scene.get("labels", [])):
        if not inbox(lb["x"], lb["y"], box, pad):
            bad.append((f".labels[{i}]", [lb["x"], lb["y"]]))
    for i, c in enumerate(scene.get("cylm", [])):
        if not inbox(c["c"][0], c["c"][1], box, pad):
            bad.append((f".cylm[{i}]", c["c"][:2]))
    for k, v in scene.get("views", {}).items():
        for w in ("pos", "tgt") if k not in ("overview", "top", "rcp") else ():
            if not inbox(v[w][0], v[w][1], box, pad):
                bad.append((f".views.{k}.{w}", v[w][:2]))

    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("out")
    ap.add_argument("--box", nargs=4, type=float, required=True, metavar=("X0", "Y0", "X1", "Y1"))
    ap.add_argument("--rename", action="append", default=[], metavar="OLD=NEW",
                    help="rename a room label; NEW may be 'NAME|subtitle' to replace the subtitle too")
    ap.add_argument("--drop-label", action="append", default=[], metavar="TEXT")
    ap.add_argument("--no-seal", action="store_true")
    ap.add_argument("--title")
    ap.add_argument("--caption")
    ap.add_argument("--note")
    a = ap.parse_args(argv)
    x0, y0, x1, y1 = a.box
    if not (x1 > x0 and y1 > y0):
        sys.exit("redact: --box needs X0 < X1 and Y0 < Y1")
    try:
        rename = dict(r.split("=", 1) for r in a.rename)
    except ValueError:
        sys.exit("redact: --rename takes OLD=NEW")
    try:
        with open(a.scene, encoding="utf-8") as f:
            scene = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"redact: can't read {a.scene}: {e}")
    box = (x0, y0, x1, y1)
    out = redact(scene, box, rename, set(a.drop_label), not a.no_seal, a.title, a.caption, a.note)
    if not out["floors"]:
        sys.exit("redact: nothing of the floor is inside that box")
    left = outside(out, box)
    if left:
        sys.exit(f"redact: {len(left)} coordinates still outside the box, e.g. {left[0]}")
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    n0 = sum(len(scene.get(k, [])) for k in POLYS + POINTS + RECTS + WHOLE_SEGS + CUT_SEGS + ("doors", "labels", "cylm"))
    n1 = sum(len(out.get(k, [])) for k in POLYS + POINTS + RECTS + WHOLE_SEGS + CUT_SEGS + ("doors", "labels", "cylm"))
    print(f"redact: kept {n1} of {n0} items, {len(out['labels'])} labels, views {', '.join(out['views'])} -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
