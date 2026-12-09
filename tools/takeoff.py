#!/usr/bin/env python3
"""takeoff.py - quantity takeoff from a fitout scene.json, every number with its error bar.

Usage:
    python3 tools/takeoff.py <scene.json> [--md takeoff.md] [--csv takeoff.csv] [--tol 0.1] [--waste 0.10]

Prints Markdown (or writes it with --md); --csv writes the same numbers as one flat table for a
spreadsheet. Pure Python, no dependencies. What it counts:

    rooms      area (m2 and sq ft, with +/-), perimeter, gross wall paint, seats, pot lights
    walls      linear metres existing / to build / to remove / options / glass;
               for new walls: drywall (both faces), 4x8 sheets, studs at 16" centres, track
    openings   doors by state and leaf width, counters and millwork openings, columns
    ceiling    2x2 tiles per zone counted against that zone's own grid: full tiles and cut tiles
    lighting   pot lights, LED strip length
    furniture  chairs, desks, tables, lounges, monitors, screens, plants

The error bars follow one rule: every length the scan gives you is good to +/-tol (default 0.1 m,
what a phone LiDAR scan delivers). So a W x L room is good to +/-(W+L) x tol, which is half its
perimeter times tol, and a wall run of n pieces to +/-n x tol. They are worst cases, not averages.
Order to the high number, and tape-measure anything you are about to cut, buy or sign for.
"""
import argparse
import csv
import io
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan_svg import BAD_SCENE, SQFT, area, bad_scene, classify, inside, load_scene  # noqa: E402  (same rules as the 2D plan)

SHEET = 1.2192 * 2.4384  # 4 x 8 ft drywall sheet, m2
STUD = 0.4064            # 16 in on centre, m


def perimeter(p):
    return sum(math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]) for i in range(len(p)))


def run_length(p):
    """Length of a thin wall footprint: for a t x L rectangle (and close enough for an L or a dogleg),
    P = 2(L + t) and A = L t, so L = (s + sqrt(s^2 - 4A)) / 2 with s = P / 2."""
    s, a = perimeter(p) / 2, area(p)
    return (s + math.sqrt(max(s * s - 4 * a, 0))) / 2


def bbox(p):
    xs, ys = [q[0] for q in p], [q[1] for q in p]
    return min(xs), min(ys), max(xs), max(ys)


def inside_bb(pt, p, bb):
    return bb[0] <= pt[0] <= bb[2] and bb[1] <= pt[1] <= bb[3] and inside(pt, p)


def tiles(zone, T, holes=(), k=6):
    """Count T x T tiles a ceiling zone needs on its own grid (origin zone['o']): full and cut.
    holes: polygons laid over this zone (room zones over the base ceiling), which it gives way to."""
    p, (ox, oy) = zone["p"], zone.get("o", zone["p"][0])
    bb = bbox(p)
    hs = [(h, bbox(h)) for h in holes]
    here = lambda pt: inside_bb(pt, p, bb) and not any(inside_bb(pt, h, hb) for h, hb in hs)
    i0, i1 = math.floor((bb[0] - ox) / T), math.ceil((bb[2] - ox) / T)
    j0, j1 = math.floor((bb[1] - oy) / T), math.ceil((bb[3] - oy) / T)
    full = cut = 0
    offs = [(n + 0.5) / k for n in range(k)]
    for i in range(i0, i1):
        for j in range(j0, j1):
            hit = sum(here((ox + (i + u) * T, oy + (j + v) * T)) for u in offs for v in offs)
            if hit == k * k:
                full += 1
            elif hit:
                cut += 1
    return full, cut


def stack(pieces, pr, H):
    """Entry for one prism: (run, height, footprint, z0, z1). A prism sitting on, or under, one already listed
    with the same footprint is merged into it and comes back as a spent (None) entry, so it is counted once."""
    p, z0, z1 = pr["p"], pr.get("z0", 0), pr.get("z1", H)
    cx, cy = sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)
    for i, e in enumerate(pieces):
        if e[0] is None:
            continue
        L, _, q, a0, a1 = e
        qx, qy = sum(v[0] for v in q) / len(q), sum(v[1] for v in q) / len(q)
        if (z0 <= a1 + 0.05 and a0 <= z1 + 0.05 and inside_bb((cx, cy), q, bbox(q)) and inside_bb((qx, qy), p, bbox(p))
                and abs(run_length(p) - L) <= 0.2 * max(L, 1e-9)):
            lo, hi = min(a0, z0), max(a1, z1)
            pieces[i] = (max(L, run_length(p)), hi - lo, q, lo, hi)
            return (None, 0, p, z0, z1)
    return (run_length(p), max(z1 - z0, 0), p, z0, z1)


def fmt(x, nd=1):
    return f"{x:,.{nd}f}"


def takeoff(scene, tol=0.1, waste=0.10):
    g = lambda key: scene.get(key) if isinstance(scene.get(key), list) else []
    meta = scene.get("meta") or {}
    H, T = float(meta.get("H", 2.7)), float(meta.get("T", 0.6096))
    floors = g("floors")
    rows = []  # (section, item, qty, unit, plus_minus, note)

    def row(sec, item, qty, unit, pm=None, note=""):
        rows.append((sec, item, qty, unit, pm, note))

    # ---------------- rooms ----------------
    shell = max(floors, key=lambda f: area(f["p"]))["p"] if floors else None
    rooms = []
    solo = len(floors) == 1          # a single-room scan: its one polygon is the shell and the room
    for f in floors:
        if f["p"] is shell and not solo:
            continue
        rooms.append({"p": f["p"], "bb": bbox(f["p"]), "names": [], "seats": 0, "pots": 0})
    open_names = []
    for lb in g("labels"):
        pt = (lb["x"], lb["y"])
        cand = [r for r in rooms if inside_bb(pt, r["p"], r["bb"])]
        name = " ".join(str(lb.get("t", "")).split()) or "?"
        (min(cand, key=lambda r: area(r["p"]))["names"] if cand else open_names).append(name)
    seat_keys = ("chairs", "bistro", "armchairs", "lounges")
    open_seats = open_pots = 0
    for key in seat_keys + ("pots",):
        for it in g(key):
            pt = (it["x"], it["y"])
            cand = [r for r in rooms if inside_bb(pt, r["p"], r["bb"])]
            field = "pots" if key == "pots" else "seats"
            if cand:
                min(cand, key=lambda r: area(r["p"]))[field] += 1
            elif field == "pots":
                open_pots += 1
            else:
                open_seats += 1
    has_seats, has_pots = any(g(k) for k in seat_keys), bool(g("pots"))
    extras = lambda s, p: (f"; {s} seats" if has_seats else "") + (f"; {p} pot lights" if has_pots else "")
    for n, r in enumerate(rooms, 1):
        r["name"] = " / ".join(r["names"]) or f"Area {n} (unlabelled)"
        a, P = area(r["p"]), perimeter(r["p"])
        r.update(a=a, P=P, da=P / 2 * tol, paint=P * H, dpaint=4 * H * tol + P * tol)
    rooms.sort(key=lambda r: -r["a"])
    for r in rooms:
        row("Rooms", r["name"], round(r["a"], 2), "m2", round(r["da"], 2),
            f"{round(r['a'] * SQFT)} sq ft; perimeter {r['P']:.2f} m; paint {r['paint']:.1f} m2 gross"
            + extras(r["seats"], r["pots"]))

    # open area = shell minus the union of rooms, by sampling (rooms may overlap)
    shell_a = area(shell) if shell else 0.0
    open_a = None
    if shell:
        sb, step, n_in, n_room = bbox(shell), 0.1, 0, 0
        y = sb[1] + step / 2
        while y < sb[3]:
            x = sb[0] + step / 2
            while x < sb[2]:
                if inside((x, y), shell):
                    n_in += 1
                    n_room += any(inside_bb((x, y), r["p"], r["bb"]) for r in rooms)
                x += step
            y += step
        open_a = shell_a * (1 - n_room / n_in) if n_in else 0.0
        P = perimeter(shell)
        if not solo:
            row("Rooms", "Open area" + (f" ({', '.join(open_names)})" if open_names else ""), round(open_a, 2), "m2",
                None, f"{round(open_a * SQFT)} sq ft; shell minus rooms" + extras(open_seats, open_pots))
        if not solo:
            row("Rooms", "Whole floor (shell)", round(shell_a, 2), "m2", round(P / 2 * tol, 2),
                f"{round(shell_a * SQFT)} sq ft; perimeter {P:.2f} m")

        row("Rooms", f"Flooring to order (+{waste:.0%} waste)", round(shell_a * (1 + waste), 1), "m2",
            round(P / 2 * tol * (1 + waste), 1), f"{round(shell_a * (1 + waste) * SQFT)} sq ft")

    # ---------------- walls ----------------
    W = {c: [] for c in ("wall", "new", "demo", "opt", "glass", "newfurn")}
    columns = 0
    for pr in g("prisms"):
        c = classify(pr)
        if c not in W:
            continue
        if c == "wall" and str(pr.get("m", "")).lower() in ("column", "col", "shaft", "pier"):
            columns += 1
            continue
        W[c].append(stack(W[c], pr, H))
    for c in W:                       # a counter and its cap, or a wall and its top plate, are one run
        W[c] = [(L, h) for L, h, *_ in W[c] if L is not None]
    for gl in g("glass"):
        L = math.hypot(gl["b"][0] - gl["a"][0], gl["b"][1] - gl["a"][1])
        W[{"demo": "demo", "opt": "opt"}.get(gl.get("s"), "glass")].append(
            (L, max(gl.get("z1", H) - gl.get("z0", 0), 0)))
    columns += len(g("cyl"))
    names = {"wall": "Existing walls (incl. exterior)", "new": "New walls to build", "demo": "Walls to remove",
             "opt": "Optional / unverified walls", "glass": "Glazing and glass partitions",
             "newfurn": "New millwork and counters (run)"}
    for c in ("new", "newfurn", "demo", "glass", "opt", "wall"):
        if not W[c]:
            continue
        L = sum(x for x, _ in W[c])
        face = sum(x * h for x, h in W[c])
        row("Walls", names[c], round(L, 2), "m", round(len(W[c]) * tol, 2),
            f"{len(W[c])} piece{'s' * (len(W[c]) != 1)}; {L / 0.3048:,.0f} ft; {face:.1f} m2 one face")
    if W["new"]:
        dry = sum(2 * x * h for x, h in W["new"])
        row("Walls", "New walls: drywall, both faces", round(dry, 1), "m2", None, f"{dry * SQFT:,.0f} sq ft")
        row("Walls", f"New walls: 4x8 sheets (+{waste:.0%})", math.ceil(dry / SHEET * (1 + waste)), "sheets")
        row("Walls", 'New walls: studs at 16" centres', sum(math.ceil(x / STUD) + 1 for x, _ in W["new"]), "studs",
            None, "plus doubles at openings and corners")
        row("Walls", "New walls: top and bottom track", round(2 * sum(x for x, _ in W["new"]), 1), "m")
    row("Openings", "Columns, shafts and piers", columns, "each")

    # ---------------- doors ----------------
    groups = {}
    for d in g("doors"):
        m = d.get("m") or "door"
        state = {"new": "new", "demo": "to remove", "opt": "optional"}.get(d.get("s"), "existing")
        w = math.hypot(d["o"][0] - d["h"][0], d["o"][1] - d["h"][1])
        groups.setdefault((m, state), []).append(w)
    for (m, state), ws in sorted(groups.items()):
        sizes = {}
        for w in ws:
            key = round(w * 1000 / 25) * 25
            sizes[key] = sizes.get(key, 0) + 1
        what = {"door": "Doors", "counter": "Counter openings", "millwork": "Millwork doors"}.get(m, m.title())
        row("Openings", f"{what}, {state}", len(ws), "each", None,
            "; ".join(f"{n} x {mm} mm ({mm / 25.4:.0f} in)" for mm, n in sorted(sizes.items())))

    # ---------------- ceiling, lighting ----------------
    tot_full = tot_cut = 0
    tot_a = 0.0
    tops = [z["p"] for z in g("ceil") if not z.get("base")]
    for z in g("ceil"):
        full, cut = tiles(z, T, tops if z.get("base") else ())
        a = (full + cut) and area(z["p"]) - (sum(area(h) for h in tops) if z.get("base") else 0)
        tot_full, tot_cut, tot_a = tot_full + full, tot_cut + cut, tot_a + a
        row("Ceiling", f"Zone {z.get('n', '?')}", full + cut, "tiles", None,
            f"{full} full + {cut} cut; {a:.1f} m2" + (" (base ceiling, less the room zones)" if z.get("base") and tops else ""))
    if g("ceil"):
        row("Ceiling", f"Ceiling tiles to order (+{waste:.0%})", math.ceil((tot_full + tot_cut) * (1 + waste)), "tiles",
            None, f"{tot_full} full + {tot_cut} cut over {tot_a:.1f} m2; tile {T * 1000:.0f} mm")
    if g("pots"):
        row("Lighting", "Pot lights", len(g("pots")), "each")
    # LED: every k='led' prism, plus the scene's `led` strip(s) unless a prism already draws the same run
    led_pr = [pr for pr in g("prisms") if classify(pr) == "led"]
    led_len = sum(run_length(pr["p"]) for pr in led_pr)
    led = scene.get("led")
    for s in (led if isinstance(led, list) else [led] if isinstance(led, dict) else []):
        if not (isinstance(s, dict) and "a" in s and "b" in s):
            continue
        L = math.hypot(s["b"][0] - s["a"][0], s["b"][1] - s["a"][1])
        mx, my = (s["a"][0] + s["b"][0]) / 2, (s["a"][1] + s["b"][1]) / 2
        cen = lambda p: (sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p))
        if not any(abs(run_length(pr["p"]) - L) <= 0.2 * L and math.dist(cen(pr["p"]), (mx, my)) < 0.15 for pr in led_pr):
            led_len += L

    if led_len:
        row("Lighting", "LED strip", round(led_len, 2), "m", None, f"{led_len / 0.3048:.0f} ft")

    # ---------------- furniture ----------------
    for key, what in (("chairs", "Chairs"), ("desks", "Desks"), ("tables", "Tables"), ("rounds", "Round tables"),
                      ("lounges", "Lounge seats"), ("armchairs", "Armchairs"), ("bistro", "Bistro stools"),
                      ("monitors", "Monitors"), ("screens", "Wall screens"), ("plants", "Plants")):
        if g(key):
            row("Furniture", what, len(g(key)), "each")
    return rows, {"title": meta.get("title", "Floor"), "tol": tol, "waste": waste, "H": H, "T": T,
                  "accuracy": meta.get("accuracy")}


def to_markdown(rows, info):
    out = [f"# Quantity takeoff: {info['title']}", "",
           f"Every measured length is good to about ±{info['tol']:g} m, so each ± below is a worst case. "
           "Order to the high number, and tape-measure anything you are about to cut, buy or sign for. "
           f"Wall height {info['H']:g} m; paint areas are gross (openings not deducted).", ""]
    sec = None
    for s, item, qty, unit, pm, note in rows:
        if s != sec:
            sec = s
            out += ["", f"## {s}", "", "| Item | Quantity | ± | Notes |", "|---|---:|---:|---|"]
        q = fmt(qty, 2 if unit in ("m2", "m") else 0) if isinstance(qty, float) else f"{qty:,}"
        out.append(f"| {item.replace('m2', 'm²')} | {q} {unit.replace('m2', 'm²')} | {'' if pm is None else '±' + fmt(pm, 2)} | {note.replace('m2', 'm²')} |")
    out += ["", "_Generated by fitout `tools/takeoff.py` from scene.json. Not a survey; a takeoff for planning and quotes._"]
    return "\n".join(out) + "\n"


def to_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "item", "quantity", "unit", "plus_minus", "notes"])
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene")
    ap.add_argument("--md", help="write Markdown here instead of printing it")
    ap.add_argument("--csv", help="also write a CSV")
    ap.add_argument("--tol", type=float, default=0.1, help="accuracy of every measured length, m (default 0.1)")
    ap.add_argument("--waste", type=float, default=0.10, help="waste allowance on orders (default 0.10)")
    a = ap.parse_args()
    scene = load_scene(a.scene, "takeoff")
    try:
        rows, info = takeoff(scene, a.tol, a.waste)
    except BAD_SCENE as e:
        bad_scene("takeoff", e)

    md = to_markdown(rows, info)
    if a.md:
        open(a.md, "w", encoding="utf-8").write(md)
        print(f"wrote {a.md}")
    else:
        sys.stdout.write(md)
    if a.csv:
        open(a.csv, "w", encoding="utf-8", newline="").write(to_csv(rows))
        print(f"wrote {a.csv}", file=sys.stderr if not a.md else sys.stdout)


if __name__ == "__main__":
    main()
