#!/usr/bin/env python3
"""Robustness test: the rooms and inputs real users hit that a big open-plan scan never exercises.

    python3 tests/test_robustness.py         (a few seconds; needs numpy + Pillow)

  * a washroom and a corridor, where the walls out-area the floor (up-axis call, scale bar)
  * the same room exported Z-up
  * a stray kilometre-long triangle, which once asked the sampler for billions of points
  * a scene with new low millwork, new glass and doors, hostile colours, a junk north angle
  * a fit sketch with a colour it can't read
"""
import json, struct, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import plan_svg  # noqa: E402

PY = [sys.executable, "-I"]
FAIL = []


def check(ok, what):
    print(("  ok    " if ok else "  FAIL  ") + what)
    if not ok:
        FAIL.append(what)


def grid(c0, u, v, n=6):
    """n x n quads on the parallelogram c0 + s*u + t*v, as triangles."""
    c0, u, v = (np.asarray(a, float) for a in (c0, u, v))
    out = []
    for i in range(n):
        for j in range(n):
            p = lambda a, b: c0 + (a / n) * u + (b / n) * v
            out += [[p(i, j), p(i + 1, j), p(i + 1, j + 1)], [p(i, j), p(i + 1, j + 1), p(i, j + 1)]]
    return out


def room(w, d, h):
    """Empty Y-up room: x 0..w, z 0..d, y 0..h, plus a low cabinet so the slice has a little furniture."""
    t = []
    t += grid((0, 0, 0), (w, 0, 0), (0, 0, d))          # floor
    t += grid((0, h, 0), (w, 0, 0), (0, 0, d))          # ceiling
    t += grid((0, 0, 0), (w, 0, 0), (0, h, 0))          # wall z=0
    t += grid((0, 0, d), (w, 0, 0), (0, h, 0))          # wall z=d
    t += grid((0, 0, 0), (0, 0, d), (0, h, 0))          # wall x=0
    t += grid((w, 0, 0), (0, 0, d), (0, h, 0))          # wall x=w
    t += grid((0.1, 0.85, 0.1), (0.5, 0, 0), (0, 0, 0.4), 2)   # vanity top
    return np.array(t, float)


def write_ply(tris, path, z_up=False):
    V = tris.reshape(-1, 3).copy()
    if z_up:
        V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], 1)    # Y-up (x, y, z) -> Z-up (x, -z, y)
    vd = np.zeros(len(V), [("x", "<f4"), ("y", "<f4"), ("z", "<f4")])
    vd["x"], vd["y"], vd["z"] = V.T
    fd = np.zeros(len(tris), [("n", "u1"), ("i", "<i4", (3,))])
    fd["n"] = 3
    fd["i"] = np.arange(len(V)).reshape(-1, 3)
    hdr = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(V)}\n"
           "property float x\nproperty float y\nproperty float z\n"
           f"element face {len(tris)}\nproperty list uchar int vertex_indices\nend_header\n")
    path.write_bytes(hdr.encode() + vd.tobytes() + fd.tobytes())


def ingest(scan, out, *extra):
    t0 = time.time()
    r = subprocess.run(PY + [str(ROOT / "tools/ingest.py"), str(scan), str(out), *extra],
                       capture_output=True, text=True, timeout=300)
    return r, time.time() - t0


def scans(tmp):
    print("scans")
    for name, (w, d, h), z_up, want in (("washroom", (1.6, 1.2, 2.4), False, "Y"),
                                         ("washroom-zup", (1.6, 1.2, 2.4), True, "Z"),
                                         ("corridor", (1.2, 2.2, 2.5), False, "Y")):
        f = tmp / f"{name}.ply"
        write_ply(room(w, d, h), f, z_up)
        r, _ = ingest(f, tmp / name)
        check(r.returncode == 0, f"{name}: ingests ({r.stderr.strip()[-200:] or 'no errors'})")
        if r.returncode:
            continue
        meta = json.loads((tmp / name / "scan.json").read_text())
        check(meta["up_axis"]["source"] == want, f"{name}: up axis {meta['up_axis']['source']} (want {want})")
        check(all((tmp / name / p).is_file() for p in ("topdown.png", "slice.png", "overlay.png")), f"{name}: all three plan images")

    f = tmp / "stray.ply"
    t = room(4, 3, 2.7)
    stray = np.array([[[-2000, 0, -2000], [2000, 0, -2000], [0, 2.0, 2000]]], float)   # a 4 km sliver: a classic bad scan edge
    write_ply(np.concatenate([t, stray]), f)
    r, dt = ingest(f, tmp / "stray", "--up", "y", "--units", "m")
    check(r.returncode == 0 and dt < 60, f"stray 4 km triangle: ingests in {dt:.1f} s (rc {r.returncode})")
    check("Traceback" not in r.stderr, "stray triangle: no traceback")

    # damaged files must stop with one plain line, never a traceback or a read past the end
    js = json.dumps({"asset": {"version": "2.0"}, "buffers": [{"byteLength": 36}],
                     "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
                     "accessors": [{"bufferView": 0, "componentType": 5126, "count": 1000, "type": "VEC3"}],
                     "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
                     "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}).encode()
    js += b" " * (-len(js) % 4)
    binc = bytes(36)
    glb = (struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binc), 0x004E4942) + binc)
    f = tmp / "truncated.glb"
    f.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(glb)) + glb)
    r, _ = ingest(f, tmp / "trunc")
    check(r.returncode != 0 and "Traceback" not in r.stderr and "fitout ingest:" in r.stderr,
          f"truncated GLB accessor: a plain error ({r.stderr.strip()[-110:]})")
    las = bytearray(400)
    las[:4], las[24:26], las[104] = b"LASF", bytes([1, 2]), 2
    struct.pack_into("<IBHI", las, 96, 5000, 2, 26, 10)     # point data offset past the end of the file
    f = tmp / "damaged.las"
    f.write_bytes(bytes(las))
    r, _ = ingest(f, tmp / "las")
    check(r.returncode != 0 and "Traceback" not in r.stderr and "damaged" in r.stderr,
          f"damaged LAS header: a plain error ({r.stderr.strip()[-110:]})")


SCENE = {
    "meta": {"H": 2.7, "T": 0.15, "title": "Hostile <script>x</script>", "north": "abc"},
    "floors": [{"p": [[0, 0], [6, 0], [6, 4], [0, 4]], "c": 'red" onload="alert(1)'}],
    "prisms": [{"p": [[1, 1], [3, 1], [3, 1.6], [1, 1.6]], "z0": 0, "z1": 1.05, "k": "furn", "s": "new"},
               {"p": [[0.98, 0.98], [3.02, 0.98], [3.02, 1.62], [0.98, 1.62]], "z0": 1.05, "z1": 1.09, "k": "furn", "s": "new"},
               {"p": [[0, 2], [6, 2], [6, 2.1], [0, 2.1]], "z0": 0, "z1": 1.1, "k": "arch", "s": "new"},
               {"p": [[0, 0], [6, 0], [6, 0.15], [0, 0.15]], "z0": 0, "z1": 2.7, "k": "arch"}],
    "glass": [{"a": [4, 3], "b": [6, 3], "t": 0.05, "z0": 0, "z1": 2.7, "s": "new"}],
    "doors": [{"h": [4, 1], "o": [4, 1.9], "sw": [1, 0], "s": "new", "m": "door"}],
    "labels": [{"x": 2, "y": 3, "t": "</text><script>alert(1)</script>"}],
}


def scene(tmp):
    print("scene outputs")
    check(plan_svg.classify(SCENE["prisms"][0]) == "newfurn", "new 1.05 m counter is new millwork")
    check(plan_svg.classify(SCENE["prisms"][2]) == "new", "new 1.1 m pony wall (k=arch) is a new wall")
    f = tmp / "scene.json"
    f.write_text(json.dumps(SCENE))
    r = subprocess.run(PY + [str(ROOT / "tools/plan_svg.py"), str(f), str(tmp / "plan.svg")], capture_output=True, text=True)
    check(r.returncode == 0, f"plan_svg renders a hostile scene ({r.stderr.strip()[-200:] or 'ok'})")
    if r.returncode == 0:
        svg = (tmp / "plan.svg").read_text(encoding="utf-8")
        check("onload" not in svg and "<script" not in svg, "plan_svg: no markup gets through")
        check('fill="#f4f4f2"' in svg, "plan_svg: a bad floor colour falls back")
        check(svg.count("#3b82f6") >= 4, "plan_svg: new counter, pony wall, glass and door are all blue")
        check("rotate(0.0)" in svg, "plan_svg: a junk north angle reads as 0")
    subprocess.run(PY + [str(ROOT / "tools/plan_dxf.py"), str(f), str(tmp / "plan.dxf")], check=True, capture_output=True)
    dxf = (tmp / "plan.dxf").read_text(encoding="cp1252")
    check("A-FURN-NEW" in dxf, "DXF: new millwork on its own layer")
    r = subprocess.run(PY + [str(ROOT / "tools/takeoff.py"), str(f), "--md", str(tmp / "t.md")], capture_output=True, text=True)
    md = (tmp / "t.md").read_text(encoding="utf-8") if r.returncode == 0 else r.stderr
    check("New millwork and counters" in md, "takeoff: new millwork gets its own line, not drywall")
    row = next((l for l in md.splitlines() if "New millwork" in l), "")
    check("| 2.04 m |" in row and "1 piece;" in row, f"takeoff: a counter and its cap are one 2.04 m run ({row.strip()})")

    def run(tool, sc, *extra):
        g = tmp / "s.json"
        g.write_text(json.dumps(sc))
        out = tmp / ("o.md" if tool == "takeoff" else "o.svg" if tool == "plan_svg" else "o.dxf")
        args = [str(g)] + (["--md", str(out)] if tool == "takeoff" else [str(out)]) + list(extra)
        r = subprocess.run(PY + [str(ROOT / f"tools/{tool}.py"), *args], capture_output=True, text=True)
        return r, (out.read_text(encoding="cp1252" if tool == "plan_dxf" else "utf-8") if r.returncode == 0 else "")

    solo = {"meta": {"H": 2.4}, "floors": [{"p": [[0, 0], [2, 0], [2, 1.5], [0, 1.5]]}],
            "labels": [{"x": 1, "y": 0.7, "t": "JANITOR"}]}
    r, md = run("takeoff", solo)
    check(r.returncode == 0 and "| JANITOR | 3.00 m² |" in md and "Open area" not in md and "shell" not in md,
          "single-room scan: the one floor is the room, with its area")
    r, svg = run("plan_svg", solo)
    check(r.returncode == 0 and "3.0 m" in svg, "single-room scan: the 2D plan labels its area")

    for tool in ("plan_svg", "plan_dxf", "takeoff"):
        bad = {"floors": solo["floors"], "prisms": [{"p": [[0, 0], [1, 0], [1, 0.1]], "z0": "tall", "z1": 1}]}
        r, _ = run(tool, bad)
        check(r.returncode != 0 and "Traceback" not in r.stderr and "wrong-type" in r.stderr,
              f"{tool}: a wrong-type field is a plain error ({r.stderr.strip()[-90:]})")
    r = subprocess.run(PY + [str(ROOT / "tools/takeoff.py"), str(tmp / "nope.json")], capture_output=True, text=True)
    check(r.returncode != 0 and "Traceback" not in r.stderr, "takeoff: a missing file is a plain error")

    strip = {"a": [0.5, 1.2], "b": [2.5, 1.2], "z0": 0.1, "z1": 0.12, "n": [0, 1]}
    led_pr = {"p": [[0.5, 1.19], [2.5, 1.19], [2.5, 1.21], [0.5, 1.21]], "z0": 0.1, "z1": 0.12, "k": "led"}
    leds = lambda md: next((l for l in md.splitlines() if l.startswith("| LED strip")), "")
    for led, prisms, want in ((strip, [], "2.00 m"), ([strip], [], "2.00 m"), (strip, [led_pr], "2.00 m"),
                              ({**strip, "a": [0.5, 0.2], "b": [2.5, 0.2]}, [led_pr], "4.00 m")):

        r, md = run("takeoff", {**solo, "led": led, "prisms": prisms})
        check(f"| LED strip | {want} |" in md,
              f"LED: {type(led).__name__} + {len(prisms)} prism -> {want} ({leds(md).strip() or r.stderr.strip()[-80:]})")


def sketch(tmp):
    print("fit sketch")
    spec = {"title": "t", "scale_px_per_m": 100,
            "items": [{"type": "room", "rect": [0, 0, 2, 2], "label": "CLOSET", "colour": "not-a-colour"}]}
    f = tmp / "fit.json"
    f.write_text(json.dumps(spec))
    r = subprocess.run(PY + [str(ROOT / "tools/fit_sketch.py"), str(f), str(tmp / "fit.png")], capture_output=True, text=True)
    check(r.returncode != 0 and "Traceback" not in r.stderr and "CLOSET" in r.stderr,
          f"bad colour: a plain error naming the item ({r.stderr.strip()[-120:]})")
    spec["items"][0]["colour"] = "lightblue"
    f.write_text(json.dumps(spec))
    r = subprocess.run(PY + [str(ROOT / "tools/fit_sketch.py"), str(f), str(tmp / "fit.png")], capture_output=True, text=True)
    check(r.returncode == 0, "CSS colour names work")
    spec["items"] = [{"type": "wall", "style": "demo", "pts": [[0, 0], [2, 0]]}]
    f.write_text(json.dumps(spec))
    r = subprocess.run(PY + [str(ROOT / "tools/fit_sketch.py"), str(f), str(tmp / "fit.png")], capture_output=True, text=True)
    check(r.returncode == 0, f"a demo wall draws ({r.stderr.strip()[-80:] or 'ok'})")
    spec["items"][0]["style"] = "load-bearing"
    f.write_text(json.dumps(spec))
    r = subprocess.run(PY + [str(ROOT / "tools/fit_sketch.py"), str(f), str(tmp / "fit.png")], capture_output=True, text=True)
    check(r.returncode != 0 and "Traceback" not in r.stderr and "demo" in r.stderr,
          f"unknown wall style: a plain error listing the styles ({r.stderr.strip()[-80:]})")
    spec["items"] = [{"type": "room", "rect": [0, 0, 2, 2], "colour": "white"}]
    f.write_text(json.dumps(spec))
    r = subprocess.run(PY + [str(ROOT / "tools/fit_sketch.py"), str(f), str(tmp / "fit.png")], capture_output=True, text=True)
    check(r.returncode == 0, f"a sketch drawn all in white still renders ({r.stderr.strip()[-80:] or 'ok'})")



if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        scans(tmp)
        scene(tmp)
        sketch(tmp)
    print("\n" + ("ALL PASSED" if not FAIL else f"{len(FAIL)} FAILED"))
    sys.exit(1 if FAIL else 0)
