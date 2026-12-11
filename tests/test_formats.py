#!/usr/bin/env python3
"""Round-trip test: re-export the example scan in every format fitout reads, ingest each, and check
the floor, ceiling, wall angle and footprint match the original GLB.

    python3 tests/test_formats.py            (about a minute; needs numpy + Pillow)
    python3 tests/test_formats.py --keep     (keep the fixtures folder)

.laz and .e57 are also tested when laspy[lazrs] / pye57 are installed. Formats that go through
Blender or Apple Model I/O (USDZ, FBX, ...) are not exercised here.
"""
import contextlib, io, json, shutil, struct, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import scanio  # noqa: E402

SRC = ROOT / "examples/office-floor/input/scan.glb"
PPM = 20
MESH_TOL = {"floor": 0.002, "ceil": 0.002, "yaw": 0.05, "bbox": 0.02}
# Point clouds carry no surface normals, so their wall angle comes from how sharply wall points stack
# into columns, not from the mesh's area-weighted normals; the two disagree by about 0.3 deg on the
# example wing. 0.5 deg is under 6 cm of drift across 12 m, inside the +/-0.1 m a phone scan claims.
POINT_TOL = {"floor": 0.01, "ceil": 0.02, "yaw": 0.5, "bbox": 0.10}


# ---------------------------------------------------------------- fixture writers
def tex_colour(s, ti, uv):
    c = np.full((len(ti), 3), 170, np.uint8)
    tx = s["texid"][ti]
    for t in np.unique(tx):
        m = tx == t
        if t >= 0:
            im = s["imgs"][t]; h, w = im.shape[:2]
            c[m] = im[np.clip((uv[m, 1] % 1) * h, 0, h - 1).astype(int), np.clip((uv[m, 0] % 1) * w, 0, w - 1).astype(int)]
        elif t in s["base_col"]:
            c[m] = s["base_col"][t]
    return c


def zup(v):                      # Y-up (x, y, z) -> Z-up (x, -z, y)
    return np.stack([v[..., 0], -v[..., 2], v[..., 1]], -1)


def write_textures(s, d):
    for t, im in enumerate(s["imgs"]):
        if im is not None: Image.fromarray(im).save(d / f"tex{t}.png")


def write_obj(s, path, z_up=False, textures=True):
    T = len(s["tris"])
    V = s["tris"].reshape(-1, 3)
    if z_up: V = zup(V)
    idx = np.arange(1, 3 * T + 1).reshape(T, 3)
    with open(path, "w") as f:
        if textures: f.write("mtllib scan.mtl\n")
        np.savetxt(f, V, fmt="v %.17g %.17g %.17g")
        if textures:
            uv = s["uvs"].reshape(-1, 2).copy(); uv[:, 1] = 1.0 - uv[:, 1]    # OBJ v=0 is the bottom row
            np.savetxt(f, uv, fmt="vt %.17g %.17g")
        for t in np.unique(s["texid"]):
            m = s["texid"] == t
            if textures:
                f.write(f"usemtl m{t}\n")
                np.savetxt(f, np.repeat(idx[m], 2, axis=1), fmt="f %d/%d %d/%d %d/%d")
            else:
                np.savetxt(f, idx[m], fmt="f %d %d %d")
    if textures:
        with open(path.parent / "scan.mtl", "w") as f:
            for t in np.unique(s["texid"]):
                f.write(f"newmtl m{t}\n")
                if t >= 0: f.write(f"Kd 1 1 1\nmap_Kd -s 1 1 1 tex{t}.png\n")
                else: f.write("Kd %.4f %.4f %.4f\n" % tuple(np.array(s["base_col"].get(t, (170,) * 3)) / 255))


def write_gltf(s, d):
    blobs, bvs, accs, prims, mats, imgs, texs, off = [], [], [], [], [], [], [], 0

    def add(arr, typ):
        nonlocal off
        arr = arr.astype(np.float32); b = arr.tobytes()
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(b)}); blobs.append(b); off += len(b)
        accs.append({"bufferView": len(bvs) - 1, "componentType": 5126, "count": len(arr), "type": typ,
                     "min": arr.min(0).tolist(), "max": arr.max(0).tolist()})
        return len(accs) - 1

    for t in np.unique(s["texid"]):
        m = s["texid"] == t
        prim = {"attributes": {"POSITION": add(s["tris"][m].reshape(-1, 3), "VEC3"),
                               "TEXCOORD_0": add(s["uvs"][m].reshape(-1, 2), "VEC2")}, "material": len(mats)}
        if t >= 0:
            imgs.append({"uri": f"tex{t}.png"}); texs.append({"source": len(imgs) - 1})
            mats.append({"pbrMetallicRoughness": {"baseColorTexture": {"index": len(texs) - 1}}})
        else:
            c = np.array(s["base_col"].get(t, (170,) * 3)) / 255
            mats.append({"pbrMetallicRoughness": {"baseColorFactor": [*c.tolist(), 1]}})
        prims.append(prim)
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
          "meshes": [{"primitives": prims}], "buffers": [{"uri": "scan.bin", "byteLength": off}],
          "bufferViews": bvs, "accessors": accs, "materials": mats, "images": imgs, "textures": texs}
    (d / "scan.bin").write_bytes(b"".join(blobs))
    (d / "scan.gltf").write_text(json.dumps(js))


def write_ply_mesh(s, path):
    T = len(s["tris"]); V = s["tris"].reshape(-1, 3)
    C = tex_colour(s, np.repeat(np.arange(T), 3), s["uvs"].reshape(-1, 2))
    vd = np.zeros(len(V), [("x", "<f8"), ("y", "<f8"), ("z", "<f8"), ("r", "u1"), ("g", "u1"), ("b", "u1")])
    vd["x"], vd["y"], vd["z"] = V.T; vd["r"], vd["g"], vd["b"] = C.T
    fd = np.zeros(T, [("n", "u1"), ("i", "<i4", (3,))]); fd["n"] = 3; fd["i"] = np.arange(3 * T).reshape(T, 3)
    hdr = (f"ply\nformat binary_little_endian 1.0\ncomment fitout test\nelement vertex {len(V)}\n"
           "property double x\nproperty double y\nproperty double z\n"
           "property uchar red\nproperty uchar green\nproperty uchar blue\n"
           f"element face {T}\nproperty list uchar int vertex_indices\nend_header\n")
    path.write_bytes(hdr.encode() + vd.tobytes() + fd.tobytes())


def write_stl_mm(s, path):
    T = len(s["tris"])
    rec = np.zeros(T, [("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["v"] = s["tris"] * 1000.0
    path.write_bytes(b"fitout test, millimetres".ljust(80, b"\0") + struct.pack("<I", T) + rec.tobytes())


def sample_points(s, n, seed=1):
    tris = s["tris"]
    a = 0.5 * np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
    rng = np.random.default_rng(seed)
    ti = rng.choice(len(tris), n, p=a / a.sum())
    r1, r2 = rng.random(n), rng.random(n)
    f = r1 + r2 > 1; r1[f], r2[f] = 1 - r1[f], 1 - r2[f]
    w = np.stack([1 - r1 - r2, r1, r2], 1)
    return np.einsum("nk,nkc->nc", w, tris[ti]), tex_colour(s, ti, np.einsum("nk,nkc->nc", w, s["uvs"][ti]))


def write_ply_points(P, C, path):
    vd = np.zeros(len(P), [("x", "<f8"), ("y", "<f8"), ("z", "<f8"), ("r", "u1"), ("g", "u1"), ("b", "u1")])
    vd["x"], vd["y"], vd["z"] = P.T; vd["r"], vd["g"], vd["b"] = C.T
    hdr = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(P)}\nproperty double x\nproperty double y\n"
           "property double z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n")
    path.write_bytes(hdr.encode() + vd.tobytes())


def write_pcd(P, C, path):
    u = (C[:, 0].astype(np.uint32) << 16) | (C[:, 1].astype(np.uint32) << 8) | C[:, 2].astype(np.uint32)
    d = np.zeros(len(P), [("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("rgb", "<u4")])
    d["x"], d["y"], d["z"] = P.T; d["rgb"] = u
    hdr = (f"# .PCD v0.7 - fitout test\nVERSION 0.7\nFIELDS x y z rgb\nSIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\n"
           f"WIDTH {len(P)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS {len(P)}\nDATA binary\n")
    path.write_bytes(hdr.encode() + d.tobytes())


def write_las(P, C, path):      # LAS 1.2, point format 2, Z-up
    Z = zup(P); off = Z.min(0); sc = 0.001
    hdr = bytearray(227)
    hdr[0:4] = b"LASF"; hdr[24], hdr[25] = 1, 2
    hdr[26:58] = b"fitout test".ljust(32, b"\0")
    struct.pack_into("<HIIBHI", hdr, 94, 227, 227, 0, 2, 26, len(Z))
    struct.pack_into("<3d3d", hdr, 131, sc, sc, sc, *off)
    mx, mn = Z.max(0), Z.min(0)
    struct.pack_into("<6d", hdr, 179, mx[0], mn[0], mx[1], mn[1], mx[2], mn[2])
    rec = np.zeros(len(Z), [("xyz", "<i4", (3,)), ("i", "<u2"), ("rb", "u1"), ("cl", "u1"), ("sa", "i1"),
                            ("ud", "u1"), ("ps", "<u2"), ("rgb", "<u2", (3,))])
    rec["xyz"] = np.round((Z - off) / sc).astype(np.int32); rec["rgb"] = C.astype(np.uint16) * 257
    path.write_bytes(bytes(hdr) + rec.tobytes())


def write_optional(P, C, d):
    made, skipped = [], []
    try:
        import laspy
        Z = zup(P)
        h = laspy.LasHeader(point_format=2, version="1.2"); h.scales = [0.001] * 3; h.offsets = Z.min(0)
        las = laspy.LasData(h); las.x, las.y, las.z = Z.T
        las.red, las.green, las.blue = (C.astype(np.uint16) * 257).T
        las.write(str(d / "scan.laz")); made.append("scan.laz")
    except Exception as e:
        skipped.append(f"laz ({type(e).__name__}: {str(e)[:60]})")
    try:
        import pye57
        Z = zup(P); e57 = pye57.E57(str(d / "scan.e57"), mode="w")
        e57.write_scan_raw({"cartesianX": Z[:, 0], "cartesianY": Z[:, 1], "cartesianZ": Z[:, 2],
                            "colorRed": C[:, 0], "colorGreen": C[:, 1], "colorBlue": C[:, 2]})
        e57.close(); made.append("scan.e57")
    except Exception as e:
        skipped.append(f"e57 ({type(e).__name__}: {str(e)[:60]})")
    return made, skipped


# ---------------------------------------------------------------- run + compare
def ingest(path, out, *extra):
    r = subprocess.run([sys.executable, str(ROOT / "tools/ingest.py"), str(path), str(out),
                        "--px-per-m", str(PPM), *extra], capture_output=True, text=True)
    return r, (json.loads((out / "scan.json").read_text()) if r.returncode == 0 else None)


def compare(ref, got, tol):
    errs = []
    d = {"floor": abs(got["floor_y"] - ref["floor_y"]),
         "ceil": abs((got["ceiling_y"] or 1e9) - ref["ceiling_y"]),
         "yaw": abs(got["yaw_deg"] - ref["yaw_deg"]),
         "bbox": max(abs(got["bbox_m"]["width"] - ref["bbox_m"]["width"]),
                     abs(got["bbox_m"]["height"] - ref["bbox_m"]["height"]))}
    # a different (in-tolerance) wall angle legitimately changes the bounding box of a long room by
    # about length * sin(angle difference); wall-to-wall distances are unchanged by rotation
    turn = np.sin(np.radians(d["yaw"])) * max(ref["bbox_m"]["width"], ref["bbox_m"]["height"])
    for k, v in d.items():
        t = tol[k] + (turn if k == "bbox" else 0)
        if v > t: errs.append(f"{k} off by {v:.4g} (tolerance {t:.3g})")
    return d, errs


def main():
    keep = "--keep" in sys.argv
    if not SRC.is_file(): sys.exit(f"missing example scan {SRC}")
    tmp = Path(tempfile.mkdtemp(prefix="fitout-test-"))
    t0 = time.time()
    try:
        s = scanio.gltf_scan(SRC)
        fx = tmp / "fixtures"; fx.mkdir()
        write_textures(s, fx)
        write_obj(s, fx / "scan.obj")
        zd = fx / "zup"; zd.mkdir(); write_obj(s, zd / "scan_zup.obj", z_up=True, textures=False)
        write_gltf(s, fx)
        write_ply_mesh(s, fx / "scan_mesh.ply")
        write_stl_mm(s, fx / "scan_mm.stl")
        P, C = sample_points(s, 1_500_000)
        write_ply_points(P, C, fx / "scan_points.ply")
        write_pcd(P, C, fx / "scan.pcd")
        write_las(P, C, fx / "scan.las")
        p, c = P[:800_000], C[:800_000]
        np.savetxt(fx / "scan.xyz", np.hstack([p, c]), fmt="%.5f %.5f %.5f %d %d %d")
        with open(fx / "scan.pts", "w") as f:
            f.write(f"{len(p)}\n"); np.savetxt(f, np.hstack([p, np.full((len(p), 1), -812), c]), fmt="%.5f %.5f %.5f %d %d %d %d")
        with open(fx / "scan.csv", "w") as f:
            f.write("X,Y,Z,Red,Green,Blue\n"); np.savetxt(f, np.hstack([p, c]), fmt="%.5f,%.5f,%.5f,%d,%d,%d")
        opt, skipped = write_optional(P, C, fx)
        print(f"fixtures written in {time.time() - t0:.0f} s -> {fx}")

        r, ref = ingest(SRC, tmp / "out-glb")
        if ref is None: sys.exit("reference GLB failed:\n" + r.stdout + r.stderr)
        cases = [("scan.obj", "mesh", "OBJ + MTL + textures"), ("zup/scan_zup.obj", "mesh", "OBJ, Z-up, no materials"),
                 ("scan.gltf", "mesh", "glTF + external .bin + PNGs"), ("scan_mesh.ply", "mesh", "PLY mesh, vertex colours"),
                 ("scan_mm.stl", "mesh", "binary STL in millimetres"), ("scan_points.ply", "points", "PLY point cloud"),
                 ("scan.pcd", "points", "PCD binary"), ("scan.las", "points", "LAS 1.2, Z-up"),
                 ("scan.xyz", "points", "XYZ text"), ("scan.pts", "points", "PTS (count line + intensity)"),
                 ("scan.csv", "points", "CSV with header")] + \
                [(f, "points", f.split(".")[1].upper() + " (optional reader)") for f in opt]
        fails = 0
        print(f"\nreference GLB: floor {ref['floor_y']}  ceiling {ref['ceiling_y']}  yaw {ref['yaw_deg']}  "
              f"bbox {ref['bbox_m']['width']} x {ref['bbox_m']['height']} m\n")
        print(f"{'file':22} {'what':32} {'floor':>7} {'ceil':>7} {'yaw':>6} {'bbox':>6}  up   result")
        for f, kind, what in cases:
            r, got = ingest(fx / f, tmp / ("out-" + f.replace("/", "-")))
            if got is None:
                fails += 1; print(f"{f:22} {what:32} FAILED\n{r.stdout}{r.stderr}"); continue
            d, errs = compare(ref, got, MESH_TOL if kind == "mesh" else POINT_TOL)
            if got["scan_kind"] != kind: errs.append(f"read as {got['scan_kind']}, expected {kind}")
            if f.endswith(".stl") and got["input_units"]["unit"] != "mm": errs.append("millimetres not detected")
            fails += bool(errs)
            print(f"{f:22} {what:32} {d['floor']:7.4f} {d['ceil']:7.4f} {d['yaw']:6.3f} {d['bbox']:6.3f}  "
                  f"{got['up_axis']['source']:4} {'ok' if not errs else 'FAIL: ' + '; '.join(errs)}")
        for sk in skipped: print(f"skipped {sk}")

        # bad input fails cleanly, and a scan cannot read files outside its own folder
        bad = tmp / "bad"; bad.mkdir()
        (bad / "scan.foo").write_text("x")
        (bad / "cut.ply").write_bytes((fx / "scan_points.ply").read_bytes()[:4000])
        for f, want in (("scan.foo", "unknown scan format"), ("cut.ply", "truncated")):
            r, _ = ingest(bad / f, bad / "out")
            ok = r.returncode != 0 and want in r.stderr and "Traceback" not in r.stderr
            fails += not ok
            print(f"{f:22} {'bad input -> clean error':32} {'ok' if ok else 'FAIL: ' + r.stderr[-300:]}")
        (tmp / "secret.png").write_bytes(b"not for you")
        (bad / "evil.mtl").write_text("newmtl a\nmap_Kd ../secret.png\n")
        (bad / "evil.obj").write_text("mtllib ../bad/evil.mtl\nmtllib ../../etc/passwd\n"
                                      "v 0 0 0\nv 1 0 0\nv 0 0 1\nusemtl a\nf 1 2 3\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            scanio.obj_scan(bad / "evil.obj")
        ok = buf.getvalue().count("outside its folder") == 2
        fails += not ok
        print(f"{'evil.obj':22} {'refuses files outside its folder':32} {'ok' if ok else 'FAIL: ' + buf.getvalue()}")

        print(f"\n{'ALL PASSED' if not fails else f'{fails} FAILED'} in {time.time() - t0:.0f} s")
        return 1 if fails else 0
    finally:
        if keep: print(f"kept {tmp}")
        else: shutil.rmtree(tmp, ignore_errors=True)


def test_formats():             # pytest entry point
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
