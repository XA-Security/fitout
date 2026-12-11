#!/usr/bin/env python3
"""Redaction test: a slice cut out of a scene keeps nothing from outside it.

    python3 tests/test_redact.py         (under a second; standard library only)

  * polygons clipped, points and rects outside dropped, glass and LED cut at the edge
  * doors and screens kept only when wholly inside
  * labels outside dropped, --rename rewrites label, subtitle, view and ceiling-zone names
  * eye-level cameras outside dropped, the overview re-aimed at the slice
  * the cut is sealed with a wall, unless --no-seal
  * an LED strip given as one object, as a list, or not at all
  * a slice of the shipped whole-floor example passes outside() with nothing left over
"""
import json, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import redact  # noqa: E402

PY = [sys.executable, "-I"]
FAIL = []


def check(ok, what):
    print(("  ok    " if ok else "  FAIL  ") + what)
    if not ok:
        FAIL.append(what)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def scene(led):
    """A 20 x 10 m floor: a 'Lobby' on the west half, a 'Studio' on the east half."""
    s = {
        "meta": {"H": 2.7, "title": "Whole floor", "note": "keep"},
        "floors": [{"p": rect(0, 0, 20, 10), "m": "carpet"}],
        "prisms": [
            {"p": rect(9.94, 0, 10.06, 10), "z0": 0, "z1": 2.7, "m": "wall", "k": "arch", "s": None},
            {"p": rect(2, 2, 4, 3), "z0": 0, "z1": 1.0, "m": "counter", "k": "furn", "s": "new"},
            {"p": rect(15, 2, 16, 3), "z0": 0, "z1": 0.9, "m": "millwork", "k": "furn", "s": None},
        ],
        "ceil": [{"p": rect(0, 0, 20, 10), "o": [0.1, 0.1], "n": "Lobby grid"}],
        "chairs": [{"x": 3, "y": 5, "r": 0}, {"x": 15, "y": 5, "r": 0}],
        "desks": [{"r": [12, 6, 14, 7]}, {"r": [9, 6, 11, 7]}, {"r": [2, 6, 3, 7]}],
        "glass": [{"a": [5, 8], "b": [18, 8]}],
        "screens": [{"a": [14, 9.8], "b": [16, 9.8]}, {"a": [9, 9.8], "b": [11, 9.8]}],
        "doors": [{"h": [12, 0.1], "o": [12.9, 0.1]}, {"h": [3, 0.1], "o": [3.9, 0.1]}],
        "labels": [{"x": 4, "y": 5, "t": "LOBBY", "s": "front desk"},
                   {"x": 15, "y": 5, "t": "STUDIO", "s": "camera wall"}],
        "logo": {"x": 3, "y": 2.5},
        "views": {
            "overview": {"pos": [10, 30, 20], "tgt": [10, 5, 0], "fov": 38, "name": "Overview"},
            "lobby": {"pos": [6, 5, 1.6], "tgt": [2, 5, 1.2], "fov": 60, "name": "Lobby"},
            "studio": {"pos": [18, 5, 1.6], "tgt": [13, 5, 1.2], "fov": 60, "name": "Studio, looking west"},
            "peek": {"pos": [18, 5, 1.6], "tgt": [4, 5, 1.2], "fov": 60, "name": "Into the lobby"},
        },
    }
    if led is not None:
        s["led"] = led
    return s


BOX = (10.06, 0, 20, 10)   # the east half, from the inside face of the party wall
RUN = {"a": [6, 2], "b": [16, 2], "z0": 0.1, "z1": 0.12, "n": [0, 1], "len": 10}

print("redact: one LED strip")
out = redact.redact(scene(RUN), BOX, rename={"STUDIO": "SPACE B|open plan", "Studio": "Space B"})
check(not redact.outside(out, BOX), "outside() finds nothing left outside the box")
check(len(out["floors"]) == 1 and abs(redact.area(out["floors"][0]["p"]) - 9.94 * 10) < 1e-6,
      f"floor clipped to the slice ({redact.area(out['floors'][0]['p']):.1f} of 200 m2)")
check(not any(abs(v[0] - 3) < 1 for p in out["prisms"] for v in p["p"]), "the west counter is gone")
check(any(p["m"] == "millwork" for p in out["prisms"]), "the east millwork stays")
check([c["x"] for c in out["chairs"]] == [15], "chair in the lobby dropped, chair in the studio kept")
check([d["r"] for d in out["desks"]] == [[12, 6, 14, 7]], "desks straddling or outside the box dropped")
g = out["glass"]
check(len(g) == 1 and abs(g[0]["a"][0] - 10.06) < 1e-6 and g[0]["b"][0] == 18, "glass run cut at the box edge")
check(len(out["screens"]) == 1 and out["screens"][0]["a"][0] == 14, "screen straddling the edge dropped, not cut")
check([d["h"] for d in out["doors"]] == [[12, 0.1]], "door outside dropped")
check(isinstance(out["led"], dict) and abs(out["led"]["a"][0] - 10.06) < 1e-6 and "len" not in out["led"],
      "LED strip cut at the edge, stale length removed")
check("logo" not in out, "logo outside the box dropped")
check([(lb["t"], lb["s"]) for lb in out["labels"]] == [("SPACE B", "open plan")], "label renamed, subtitle replaced, lobby label gone")
check(set(out["views"]) == {"overview", "studio"}, f"eye-level views outside dropped (kept {sorted(out['views'])})")
check(out["views"]["studio"]["name"] == "Space B, looking west", "view name reworded")
check(10.06 <= out["views"]["overview"]["tgt"][0] <= 20, "overview re-aimed at the slice")
check(out["ceil"][0]["n"] == "Lobby grid" and redact.inbox(*out["ceil"][0]["o"], BOX), "ceiling grid origin moved into the slice")
check(abs(((out["ceil"][0]["o"][0] - 0.1) / 0.6096) - round((out["ceil"][0]["o"][0] - 0.1) / 0.6096)) < 1e-6,
      "  ... by whole tiles, so the grid lines don't move")
seal = [p for p in out["prisms"] if p.get("n") == "seal"]
check(len(seal) == 1 and min(v[0] for v in seal[0]["p"]) >= 10.06 - 1e-6, "the cut is closed by one wall, inside the box")
check(out["meta"]["note"] == "keep" and out["meta"]["title"] == "Whole floor", "meta kept unless asked")

print("redact: LED as a list, and absent")
two = [dict(RUN, a=[6, 2], b=[8, 2]), dict(RUN, a=[12, 2], b=[14, 2])]
out = redact.redact(scene(two), BOX)
check(isinstance(out["led"], dict) and out["led"]["a"] == [12, 2], "the strip outside goes, the one inside stays")
out = redact.redact(scene([dict(RUN, a=[1, 2], b=[3, 2])]), BOX)
check("led" not in out, "no strip left: key removed")
out = redact.redact(scene(None), BOX, seal=False)
check("led" not in out and not any(p.get("n") == "seal" for p in out["prisms"]), "no LED key is fine; --no-seal leaves the cut open")

print("redact: command line")
with tempfile.TemporaryDirectory() as td:
    src, dst = Path(td, "in.json"), Path(td, "out.json")
    src.write_text(json.dumps(scene(RUN)))
    r = subprocess.run(PY + [str(ROOT / "tools/redact.py"), str(src), str(dst), "--box", *map(str, BOX),
                             "--rename", "STUDIO=SPACE B", "--title", "A slice"], capture_output=True, text=True)
    check(r.returncode == 0 and "kept" in r.stdout, "runs and reports what it kept")
    check(json.loads(dst.read_text())["meta"]["title"] == "A slice", "--title sets the title")
    r = subprocess.run(PY + [str(ROOT / "tools/redact.py"), str(src), str(dst), "--box", "30", "30", "40", "40"],
                       capture_output=True, text=True)
    check(r.returncode != 0 and "nothing of the floor" in r.stderr, "a box off the floor is refused")
    r = subprocess.run(PY + [str(ROOT / "tools/redact.py"), str(src), str(dst), "--box", "5", "5", "1", "1"],
                       capture_output=True, text=True)
    check(r.returncode != 0 and "X0 < X1" in r.stderr, "a back-to-front box is refused")

print("redact: a slice of the shipped example")
ex = json.loads((ROOT / "examples/office-floor/src/scene.json").read_text())
xs = [v[0] for f in ex["floors"] for v in f["p"]]
ys = [v[1] for f in ex["floors"] for v in f["p"]]
box = (min(xs), min(ys), min(xs) + 12, max(ys))
out = redact.redact(ex, box, title="A slice")
check(not redact.outside(out, box, pad=0.35),   # the seal and the exterior walls stand just outside the cut
      f"a 12 m slice of the whole floor keeps nothing beyond it (of {max(xs) - min(xs):.1f} m)")
check(len(out["prisms"]) < len(ex["prisms"]) and len(out.get("chairs", [])) < len(ex.get("chairs", [])),
      "and it really is smaller: walls and chairs past the cut are gone")

print()
print("FAILED: " + "; ".join(FAIL) if FAIL else "redact: all checks passed")
sys.exit(1 if FAIL else 0)
