#!/usr/bin/env python3
"""Exports test: DXF and quantity takeoff, against a small scene whose answers are known by hand,
then a smoke run on the worked example.

    python3 tests/test_exports.py            (a second or two; no dependencies)

If ezdxf is installed, each DXF is also opened and audited by it, as an independent reader.
"""
import json, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import plan_dxf, takeoff  # noqa: E402
from plan_svg import area, inside, place_labels, text_w  # noqa: E402

EXAMPLE = ROOT / "examples/office-wing/src/scene.json"
rect = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

# 10 x 6 m floor, a 4 x 3 m office, one new 3 m wall, one 2 m wall out, a new 900 door, one column.
# 0.5 m ceiling tiles on grids that line up with the walls, so every tile count is exact.
SCENE = {
    "meta": {"H": 2.7, "T": 0.5, "title": "Known answers"},
    "floors": [{"p": rect(0, 0, 10, 6)}, {"p": rect(1, 1, 5, 4)}],
    "labels": [{"x": 3, "y": 2.5, "t": "Office"}, {"x": 8, "y": 3, "t": "Hall\n0\nLINE"}],  # newline = injection try
    "prisms": [{"p": rect(6, 1, 9, 1.1), "z0": 0, "z1": 2.7, "k": "arch", "s": "new"},
               {"p": rect(6, 5, 8, 5.1), "z0": 0, "z1": 2.7, "k": "arch", "s": "demo"},
               {"p": rect(0, 0, 10, 0.15), "z0": 0, "z1": 2.7, "k": "arch"}],
    "doors": [{"h": [5, 2], "o": [5, 2.9], "sw": [1, 0], "m": "door", "s": "new"}],
    "cyl": [{"x": 7, "y": 3, "r": 0.2}],
    "chairs": [{"x": 2, "y": 2}, {"x": 3, "y": 2}, {"x": 8, "y": 4}],
    "ceil": [{"n": "base", "p": rect(0, 0, 10, 6), "o": [0, 0], "base": True},
             {"n": "office", "p": rect(1, 1, 5, 4), "o": [1, 1]}],
    "pots": [{"x": 2, "y": 2}, {"x": 4, "y": 3}, {"x": 8, "y": 3}],
}


def pairs(txt):
    ls = txt.splitlines()
    assert len(ls) % 2 == 0, "odd number of DXF lines"
    return [(int(ls[i]), ls[i + 1]) for i in range(0, len(ls), 2)]


def entities(pp):
    """[(type, layer, [(x, y), ...])] for the ENTITIES section; POLYLINE vertices folded in."""
    out, cur, i0 = [], None, [n for n, (c, v) in enumerate(pp) if (c, v) == (2, "ENTITIES")][0]
    for c, v in pp[i0 + 1:]:
        if c == 0:
            if v in ("VERTEX", "SEQEND"):
                continue
            if v == "ENDSEC":
                break
            cur = [v, None, []]
            out.append(cur)
        elif c == 8 and cur[1] is None:
            cur[1] = v
        elif c == 10:
            cur[2].append([float(v), None])
        elif c == 20:
            cur[2][-1][1] = float(v)
    for e in out:
        if e[0] == "POLYLINE":
            e[2] = e[2][1:]  # an R12 POLYLINE header carries a dummy 0,0 point before its VERTEXes
    return out


def ezdxf_audit(path):
    try:
        import ezdxf
    except ImportError:
        return "skipped (ezdxf not installed)"
    doc = ezdxf.readfile(path)
    errs = doc.audit().errors
    return "ok" if not errs else f"{len(errs)} errors: {errs[0].message}"


def main():
    t0, fails = time.time(), []
    check = lambda name, ok, got="": (print(f"  {'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'  (got {got})'}"),
                                      None if ok else fails.append(name))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # ---------------- takeoff, known answers ----------------
        print("takeoff on a scene with known answers")
        rows, _ = takeoff.takeoff(SCENE, tol=0.1, waste=0.10)
        R = {r[1]: r for r in rows}
        check("office 12.00 m2", R["Office"][2] == 12.0, R["Office"][2])
        check("office +/-0.70 m2 (half perimeter x 0.1)", R["Office"][4] == 0.7, R["Office"][4])
        check("office 2 seats, 2 pot lights", "2 seats; 2 pot lights" in R["Office"][5], R["Office"][5])
        oa = [r for r in rows if r[1].startswith("Open area")][0]
        check("open area 48.00 m2, Hall named once on one line", oa[2] == 48.0 and oa[1] == "Open area (Hall 0 LINE)",
              (oa[1], oa[2]))
        check("shell 60.00 m2 +/-1.60", R["Whole floor (shell)"][2:5:2] == (60.0, 1.6), R["Whole floor (shell)"])
        check("new wall 3.00 m", R["New walls to build"][2] == 3.0, R["New walls to build"][2])
        check("wall to remove 2.00 m", R["Walls to remove"][2] == 2.0, R["Walls to remove"][2])
        check("drywall 16.2 m2 (2 faces x 3 m x 2.7 m)", R["New walls: drywall, both faces"][2] == 16.2,
              R["New walls: drywall, both faces"][2])
        check("studs 9 (3 m at 16 in + 1)", R['New walls: studs at 16" centres'][2] == 9,
              R['New walls: studs at 16" centres'][2])
        check("1 column", R["Columns, shafts and piers"][2] == 1, R["Columns, shafts and piers"][2])
        check("1 new 900 mm door", R["Doors, new"][2] == 1 and "1 x 900 mm" in R["Doors, new"][5], R["Doors, new"])
        check("base ceiling 192 full tiles, 0 cut (240 less the office's 48)",
              R["Zone base"][2] == 192 and "192 full + 0 cut" in R["Zone base"][5], R["Zone base"])
        check("office ceiling 48 full tiles", R["Zone office"][2] == 48 and "48 full + 0 cut" in R["Zone office"][5],
              R["Zone office"])
        check("tiles to order 264 (240 + 10%)", R["Ceiling tiles to order (+10%)"][2] == 264,
              R["Ceiling tiles to order (+10%)"][2])
        sc = tmp / "known.json"
        sc.write_text(json.dumps(SCENE))
        r = subprocess.run([sys.executable, str(ROOT / "tools/takeoff.py"), str(sc), "--md", str(tmp / "t.md"),
                            "--csv", str(tmp / "t.csv")], capture_output=True, text=True)
        csv_rows = (tmp / "t.csv").read_text().splitlines() if r.returncode == 0 else []
        check("CLI writes Markdown and CSV", r.returncode == 0 and "| Office | 12.00 m² | ±0.70 |" in
              (tmp / "t.md").read_text() and csv_rows[0].startswith("section,item,quantity"), r.stderr[-300:])

        # ---------------- DXF, known answers ----------------
        print("DXF on the same scene")
        txt, _ = plan_dxf.build(SCENE, "mm")
        pp = pairs(txt)
        ents = entities(pp)
        check("R12 header, ends EOF", ("9", "$ACADVER") and (1, "AC1009") in pp and pp[-1] == (0, "EOF"))
        office = [e for e in ents if e[0] == "POLYLINE" and e[1] == "A-AREA"]
        check("office outline 12 000 000 mm2, north up (y flipped)",
              len(office) == 1 and abs(area(office[0][2]) - 12e6) < 1 and max(y for _, y in office[0][2]) == -1000,
              office and office[0][2])
        lay = lambda L, t="POLYLINE": sum(1 for e in ents if e[1] == L and e[0] == t)
        check("one new wall, one demo wall, one column, one door leaf + swing",
              (lay("A-WALL-NEW"), lay("A-WALL-DEMO"), lay("A-WALL", "CIRCLE"), lay("A-DOOR", "LINE"),
               lay("A-DOOR", "ARC")) == (1, 1, 1, 1, 1),
              (lay("A-WALL-NEW"), lay("A-WALL-DEMO"), lay("A-WALL", "CIRCLE"), lay("A-DOOR", "LINE"), lay("A-DOOR", "ARC")))
        check("label newline cannot inject an entity", not any(e[0] == "LINE" and e[1] is None for e in ents)
              and (1, "HALL 0 LINE") in pp, [v for c, v in pp if c == 1])
        check("accuracy line on the drawing", any(c == 1 and v.startswith("Accuracy about +/-0.1 m") for c, v in pp))
        for units, ins in (("mm", "4"), ("m", "6"), ("in", "1"), ("ft", "2")):
            out = tmp / f"known-{units}.dxf"
            r = subprocess.run([sys.executable, str(ROOT / "tools/plan_dxf.py"), str(sc), str(out), "--units", units],
                               capture_output=True, text=True)
            hp = pairs(out.read_text(encoding="cp1252")) if r.returncode == 0 else []
            i = hp.index((9, "$INSUNITS")) if (9, "$INSUNITS") in hp else -1
            check(f"--units {units}: $INSUNITS {ins}; {ezdxf_audit(out) if r.returncode == 0 else ''}",
                  r.returncode == 0 and i >= 0 and hp[i + 1][1] == ins and "error" not in ezdxf_audit(out),
                  r.stderr[-300:])

        # ---------------- room labels ----------------
        print("room labels stay clear and stay home")
        check("label widths are Helvetica's: KITCHEN 48.9 px bold at 11 px",
              round(text_w("KITCHEN", 11, True), 1) == 48.9, text_w("KITCHEN", 11, True))
        LS = {"floors": [{"p": rect(0, 0, 10, 6)}, {"p": rect(1, 1, 5, 4)}],
              "desks": [{"r": [1.6, 1.8, 4.4, 3.0]}], "chairs": [{"x": 8, "y": 3}],
              "labels": [{"x": 3, "y": 2.4, "t": "Office", "s": "two desks"},
                         {"x": 8, "y": 3, "t": "Hall", "pin": True}]}
        off, hall = place_labels(LS)
        moved = (round(off["x"], 2), round(off["y"], 2))
        check("a label dropped on a desk moves off it, clear", off["clear"] and moved != (3, 2.4), moved)

        check("...and stays in its own room", inside((off["x"], off["y"]), rect(1, 1, 5, 4)), moved)
        check("...and carries its room's area", off["area"] == 12.0, off["area"])
        check("a pinned label stays put, and says it is not clear",
              (hall["x"], hall["y"], hall["clear"]) == (8, 3, False), (hall["x"], hall["y"], hall["clear"]))

        # ---------------- the worked example ----------------

        print("worked example")
        scene = json.loads(EXAMPLE.read_text())
        rows, _ = takeoff.takeoff(scene)
        R = {r[1]: r for r in rows}
        shell = max(area(f["p"]) for f in scene["floors"])
        tiles = R["Ceiling tiles to order (+10%)"][5]
        check("ceiling zones cover the shell once (no double count)", f"over {shell:.1f} m2" in tiles, tiles)
        check("office 30.08 m2, as the plan labels it (30.1)", R["OFFICE"][2] == 30.08, R["OFFICE"][2])

        out = tmp / "example.dxf"
        r = subprocess.run([sys.executable, str(ROOT / "tools/plan_dxf.py"), str(EXAMPLE), str(out)],
                           capture_output=True, text=True)
        a = ezdxf_audit(out) if r.returncode == 0 else r.stderr[-300:]
        check(f"example DXF exports; ezdxf audit {a}", r.returncode == 0 and "error" not in a, a)

    print(f"\n{'ALL PASSED' if not fails else f'{len(fails)} FAILED'} in {time.time() - t0:.1f} s")
    return 1 if fails else 0


def test_exports():             # pytest entry point
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
