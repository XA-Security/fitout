#!/usr/bin/env python3
"""scanio.py - read a room scan from (almost) any scanner app into one shape ingest.py can use.

Read natively (pure Python + numpy + Pillow):
    meshes        .glb .gltf (+ external .bin / images)  .obj (+ .mtl textures)  .ply  .stl
    point clouds  .ply (no faces)  .las  .xyz .pts .txt .csv .asc  .pcd (ascii / binary)
Read if an optional package is installed:
    .laz  -> python3 -m pip install "laspy[lazrs]"
    .e57  -> python3 -m pip install pye57
Converted automatically with Blender (free, blender.org) when it is installed:
    .usdz .usd .usda .usdc .abc .fbx .dae .3ds .blend, and Draco/meshopt-compressed glTF
    On macOS without Blender, .usdz/.usd/.usda/.usdc/.abc fall back to Apple's Model I/O.

Every file is treated as untrusted input: nothing in it is executed, Blender runs with
--factory-startup --disable-autoexec, and a file a scan refers to (texture, .bin, .mtl)
must sit inside the scan's own folder.

Result: Y-up metres. Formats that define their up axis (glTF = Y, LAS/LAZ/E57 = Z) use it;
the rest are detected from the scan (big horizontal planes), overridable with up="y"|"z".
"""
import base64, io, json, os, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import unquote
import numpy as np
from PIL import Image

MESH_EXT = (".glb", ".gltf", ".obj", ".ply", ".stl")
POINT_EXT = (".las", ".xyz", ".pts", ".txt", ".csv", ".asc", ".pcd")
OPTIONAL_EXT = {".laz": '"laspy[lazrs]"', ".e57": "pye57"}
BLENDER_OPS = {".usdz": "wm.usd_import", ".usd": "wm.usd_import", ".usda": "wm.usd_import",
               ".usdc": "wm.usd_import", ".abc": "wm.alembic_import", ".fbx": "import_scene.fbx",
               ".dae": "wm.collada_import", ".3ds": "import_scene.max3ds", ".blend": "open",
               ".glb": "import_scene.gltf", ".gltf": "import_scene.gltf"}
MODELIO_EXT = (".usdz", ".usd", ".usda", ".usdc", ".abc")
SUPPORTED = sorted(set(MESH_EXT + POINT_EXT) | set(OPTIONAL_EXT) | set(BLENDER_OPS))
MAX_POINTS = 20_000_000   # random subsample above this; plenty for 2 cm pixels
UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "in": 0.0254, "ft": 0.3048}


class NeedsConvert(Exception):
    pass


def die(msg):
    sys.exit("fitout ingest: " + msg)


def inside(base, rel):
    """Resolve a file a scan refers to; it must stay inside the scan's folder."""
    base = Path(base).resolve()
    p = (base / unquote(str(rel)).replace("\\", "/")).resolve()
    if base != p and base not in p.parents:
        raise ValueError(f"refers to a file outside its folder: {rel}")
    return p


def mesh(tris, uvs=None, texid=None, imgs=(), base_col=None, vcol=None, up=None, nv=None):
    tris = np.asarray(tris, float)
    T = len(tris)
    if T == 0:
        die("no triangles found")
    if texid is None:
        texid, base_col = np.full(T, -2), {-2: (170, 170, 170)}
    return {"kind": "mesh", "tris": tris, "uvs": np.zeros((T, 3, 2)) if uvs is None else uvs,
            "texid": np.asarray(texid), "imgs": list(imgs), "base_col": base_col or {},
            "vcol": vcol, "up": up, "nv": int(nv if nv is not None else T * 3)}


def points(pts, col=None, up=None, n_total=None):
    pts = np.asarray(pts, float)
    ok = np.isfinite(pts).all(1)
    pts, col = pts[ok], None if col is None else np.asarray(col)[ok]
    if not len(pts):
        die("no points found")
    n_total = len(pts) if n_total is None else n_total
    if len(pts) > MAX_POINTS:
        k = np.sort(np.random.default_rng(7).choice(len(pts), MAX_POINTS, replace=False))
        pts, col = pts[k], None if col is None else col[k]
    if col is not None:
        col = np.asarray(col, float)
        col = np.clip(col * (255.0 if col.max() <= 1.0 else 1.0), 0, 255).astype(np.uint8)
    return {"kind": "points", "pts": pts, "col": col, "up": up, "n_total": int(n_total)}


def to_u8_rgb(r, g, b):
    c = np.stack([r, g, b], 1).astype(float)
    if c.size and c.max() > 255:
        c = c / 257.0                      # 16-bit colour
    elif c.size and c.max() <= 1.0:
        c = c * 255.0
    return np.clip(c, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- glTF / GLB
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def read_gltf(path):
    data = Path(path).read_bytes()
    binc = b""
    if data[:4] == b"glTF":
        if len(data) < 20:
            die("truncated GLB file")
        ver, total = struct.unpack_from("<II", data, 4)
        if ver != 2:
            die(f"unsupported glTF version {ver}")
        off, js = 12, None
        while off + 8 <= min(total, len(data)):
            n, t = struct.unpack_from("<II", data, off)
            body = data[off + 8: off + 8 + n]
            if t == 0x4E4F534A: js = json.loads(body.decode("utf-8"))
            elif t == 0x004E4942 and not binc: binc = body
            off += 8 + n + (-n % 4)
        if js is None:
            die("GLB has no JSON chunk")
    else:
        try:
            js = json.loads(data.decode("utf-8"))
        except Exception:
            die("not a glTF/GLB file")
    req = set(js.get("extensionsRequired", [])) | set(js.get("extensionsUsed", []))
    if req & {"KHR_draco_mesh_compression", "EXT_meshopt_compression"}:
        raise NeedsConvert("compressed glTF (Draco/meshopt)")
    bufs = []
    for b in js.get("buffers", []):
        uri = b.get("uri")
        if uri is None: bufs.append(binc)
        elif uri.startswith("data:"): bufs.append(base64.b64decode(uri.split(",", 1)[1]))
        else: bufs.append(inside(Path(path).parent, uri).read_bytes())
    return js, bufs


def accessor(js, bufs, idx):
    a = js["accessors"][idx]
    dt, nc, cnt = np.dtype(CT[a["componentType"]]), NC[a["type"]], a["count"]
    if "bufferView" not in a:
        out = np.zeros((cnt, nc))
    else:
        bv = js["bufferViews"][a["bufferView"]]
        buf = bufs[bv.get("buffer", 0)]
        bvo, aoff = bv.get("byteOffset", 0), a.get("byteOffset", 0)
        off = bvo + aoff
        stride = bv.get("byteStride") or dt.itemsize * nc
        end = min(bvo + bv.get("byteLength", len(buf)), len(buf))
        need = off + (cnt - 1) * stride + dt.itemsize * nc if cnt > 0 else off
        if cnt < 0 or bvo < 0 or aoff < 0 or stride < dt.itemsize * nc or need > end:
            raise ValueError(f"glTF accessor {idx} reaches past its buffer (truncated or damaged file)")
        out = np.ndarray((cnt, nc), dt, buf, off, (stride, dt.itemsize)).copy()
    if a.get("normalized") and dt.kind in "iu":
        out = np.maximum(out / float(np.iinfo(dt).max), -1.0)
    return out


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    r = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                  [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                  [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    m[:3, :3] = r * np.array(n.get("scale", [1, 1, 1]))[None, :]
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


TEX_MAX = 4096          # texture side cap: colours are sampled by UV, so a smaller copy gives the same plan


def load_tex(src):
    """Decode one texture to an RGB array, no larger than TEX_MAX on a side (Pillow's bomb check still applies)."""
    im = Image.open(src)
    im.draft("RGB", (TEX_MAX, TEX_MAX))
    if max(im.size) > TEX_MAX: im.thumbnail((TEX_MAX, TEX_MAX))
    return np.asarray(im.convert("RGB"))


def gltf_images(js, bufs, base):
    imgs, seen = [], {}
    for im in js.get("images", []):
        key = ("bv", im["bufferView"]) if "bufferView" in im else ("uri", str(im.get("uri", ""))[:256])
        if key in seen:                                  # many materials often share one image: decode it once
            imgs.append(seen[key]); continue
        try:
            if "bufferView" in im:
                bv = js["bufferViews"][im["bufferView"]]
                o = bv.get("byteOffset", 0)
                raw = bufs[bv.get("buffer", 0)][o: o + bv["byteLength"]]
            elif str(im.get("uri", "")).startswith("data:"):
                raw = base64.b64decode(im["uri"].split(",", 1)[1])
            else:
                raw = inside(base, im["uri"]).read_bytes()
            arr = load_tex(io.BytesIO(raw))
        except Exception as e:
            print(f"warning: image skipped ({e})")
            arr = None
        seen[key] = arr; imgs.append(arr)
    return imgs


MAX_TRIS = 60_000_000        # a dense phone scan is 1-5 million


def gltf_scan(path):
    js, bufs = read_gltf(path)
    imgs = gltf_images(js, bufs, Path(path).parent)
    mats = js.get("materials", [])
    P, U, TX, VC = [], [], [], []
    base_col, has_vc = {}, False

    seen, ntri = set(), [0]

    def walk(ni, parent, depth):
        nonlocal has_vc
        if depth > 64: return
        if ni in seen: die("glTF node graph is not a tree (a node is reused); re-export the scan")
        seen.add(ni)
        n = js["nodes"][ni]
        m = parent @ node_matrix(n)
        if "mesh" in n:
            for prim in js["meshes"][n["mesh"]]["primitives"]:
                at = prim["attributes"]
                if prim.get("mode", 4) != 4 or "POSITION" not in at:
                    print("warning: non-triangle primitive skipped"); continue
                pos = accessor(js, bufs, at["POSITION"])[:, :3]
                pos = pos @ m[:3, :3].T + m[:3, 3]
                idx = accessor(js, bufs, prim["indices"])[:, 0].astype(np.int64) if "indices" in prim \
                    else np.arange(len(pos))
                idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
                if idx.size and (idx.max() >= len(pos) or idx.min() < 0):
                    die("index out of range in glTF")
                ntri[0] += len(idx)
                if ntri[0] > MAX_TRIS: die(f"glTF has over {MAX_TRIS:,} triangles; decimate it in the scanner app")
                uv = accessor(js, bufs, at["TEXCOORD_0"])[:, :2] if "TEXCOORD_0" in at \
                    else np.zeros((len(pos), 2))
                tex, col = -1, (170, 170, 170)
                if "material" in prim and prim["material"] < len(mats):
                    pbr = mats[prim["material"]].get("pbrMetallicRoughness", {})
                    bt = pbr.get("baseColorTexture")
                    if bt is not None:
                        src = js["textures"][bt["index"]].get("source")
                        if src is not None and imgs[src] is not None: tex = src
                    col = tuple(int(255 * c) for c in pbr.get("baseColorFactor", [.67, .67, .67])[:3])
                vc = np.zeros((len(idx), 3, 3))
                if tex < 0 and "COLOR_0" in at:
                    c = accessor(js, bufs, at["COLOR_0"])[:, :3].astype(float)
                    vc = (c * (255.0 if c.max() <= 1.0 else 1.0))[idx]; tex = -1; has_vc = True
                elif tex < 0:
                    tex = -2 - len(base_col); base_col[tex] = col
                P.append(pos[idx]); U.append(uv[idx]); TX.append(np.full(len(idx), tex)); VC.append(vc)
        for c in n.get("children", []): walk(c, m, depth + 1)

    if not js.get("nodes"):
        die("glTF has no nodes")
    sc = js["scenes"][js.get("scene", 0)] if js.get("scenes") else {"nodes": range(len(js["nodes"]))}
    for ni in sc["nodes"]: walk(ni, np.eye(4), 0)
    if not P: die("no triangles found")
    nv = sum(js["accessors"][p["attributes"]["POSITION"]]["count"]
             for m in js.get("meshes", []) for p in m["primitives"] if "POSITION" in p["attributes"])
    return mesh(np.concatenate(P), np.concatenate(U), np.concatenate(TX), imgs, base_col,
                np.concatenate(VC) if has_vc else None, up="y", nv=nv)


# ---------------------------------------------------------------- OBJ (+ MTL)
def read_mtl(path):
    mats, cur = {}, None
    for ln in Path(path).read_text(errors="replace").splitlines():
        t = ln.strip().split(None, 1)
        if len(t) < 2: continue
        if t[0] == "newmtl": cur = t[1].strip(); mats[cur] = {"Kd": None, "map": None}
        elif cur and t[0] == "Kd":
            try: mats[cur]["Kd"] = tuple(int(255 * min(max(float(v), 0), 1)) for v in t[1].split()[:3])
            except ValueError: pass
        elif cur and t[0] == "map_Kd":
            mats[cur]["map"] = (Path(path).parent, t[1].split()[-1])   # last token = file (skips -options)
    return mats


def obj_scan(path):
    base = Path(path).parent
    vl, tl, mats = [], [], {}
    FV, FT, FM = [], [], []
    cur = None
    with open(path, "r", errors="replace") as fh:
        for ln in fh:
            if ln.startswith("v "): vl.append(ln[2:])
            elif ln.startswith("vt "): tl.append(ln[3:])
            elif ln.startswith("f "):
                vi, ti, nv_, nt_ = [], [], len(vl), len(tl)
                for tok in ln.split()[1:]:
                    p = tok.split("/")
                    a = int(p[0]); vi.append(a - 1 if a > 0 else nv_ + a)
                    if len(p) > 1 and p[1]:
                        b = int(p[1]); ti.append(b - 1 if b > 0 else nt_ + b)
                    else:
                        ti.append(-1)
                for k in range(1, len(vi) - 1):
                    FV.append((vi[0], vi[k], vi[k + 1])); FT.append((ti[0], ti[k], ti[k + 1])); FM.append(cur)
            elif ln.startswith("usemtl"):
                cur = ln[6:].strip() or None
            elif ln.startswith("mtllib"):
                try: mats.update(read_mtl(inside(base, ln[6:].strip())))
                except Exception as e: print(f"warning: material library skipped ({e})")
    if not FV:
        die("no faces in OBJ (a point-only OBJ? export PLY/XYZ instead)")
    V = parse_rows(vl)
    if V.shape[1] < 3: die("bad vertex lines in OBJ")
    F = np.asarray(FV, np.int64)
    if F.min() < 0 or F.max() >= len(V): die("face index out of range in OBJ")
    T = np.asarray(FT, np.int64)
    VT = parse_rows(tl)[:, :2] if tl else np.zeros((1, 2))
    if T.max() >= len(VT) or T.min() < -1: die("texture index out of range in OBJ")
    uvs = VT[np.maximum(T, 0)] * (T >= 0)[..., None]
    uvs[..., 1] = np.where(T >= 0, 1.0 - uvs[..., 1], 0.0)          # OBJ v=0 is the bottom row
    vcol = V[:, 3:6][F] if V.shape[1] == 6 else None
    if vcol is not None and vcol.max() <= 1.0: vcol = vcol * 255.0
    imgs, base_col, tex_of = [], {}, {}
    for name in dict.fromkeys(FM):
        m = mats.get(name)
        if m and m["map"]:
            try:
                imgs.append(load_tex(inside(*m["map"])))
                tex_of[name] = len(imgs) - 1; continue
            except Exception as e:
                print(f"warning: texture skipped ({e})")
        if vcol is not None and (not m or not m["Kd"]):
            tex_of[name] = -1; continue
        k = -2 - len(base_col); base_col[k] = (m or {}).get("Kd") or (170, 170, 170); tex_of[name] = k
    texid = np.array([tex_of[m] for m in FM])
    return mesh(V[:, :3][F], uvs, texid, imgs, base_col, vcol, up=None, nv=len(V))


def parse_rows(lines):
    """Fast numeric parse of whitespace rows; ragged rows fall back to the first 3 (or 6) values."""
    if not lines: return np.zeros((0, 3))
    k = len(lines[0].split())
    try:
        a = np.array(" ".join(lines).split(), float)
        if a.size == k * len(lines): return a.reshape(len(lines), k)
    except ValueError:
        pass
    rows = []
    for ln in lines:
        v = ln.split()
        try: rows.append([float(x) for x in v[:3]])
        except ValueError: continue
    return np.array(rows)


# ---------------------------------------------------------------- PLY
PLY_T = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2",
         "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
         "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}
ST = {"i1": "b", "u1": "B", "i2": "h", "u2": "H", "i4": "i", "u4": "I", "f4": "f", "f8": "d"}


def read_ply(path):
    data = Path(path).read_bytes()
    if not data.startswith(b"ply"): die("not a PLY file")
    i = data.find(b"end_header")
    if i < 0: die("PLY header has no end_header")
    j = data.index(b"\n", i) + 1
    fmt, elems = None, []
    for ln in data[:i].decode("ascii", "replace").splitlines():
        t = ln.split()
        if not t: continue
        try:
            if t[0] == "format": fmt = t[1]
            elif t[0] == "element": elems.append((t[1], int(t[2]), []))
            elif t[0] == "property" and elems:
                if t[1] == "list": elems[-1][2].append((t[4], PLY_T[t[2]], PLY_T[t[3]]))
                else: elems[-1][2].append((t[2], PLY_T[t[1]]))
        except (KeyError, IndexError, ValueError):
            die(f"unreadable PLY header line: {ln[:60]}")
    if fmt not in ("ascii", "binary_little_endian", "binary_big_endian"):
        die(f"unsupported PLY format {fmt}")
    out, end = {}, "<" if fmt == "binary_little_endian" else ">"
    if fmt == "ascii":
        toks, pos = data[j:].split(), 0
        for name, cnt, props in elems:
            if all(len(p) == 2 for p in props):
                k = len(props)
                arr = np.array(toks[pos: pos + cnt * k], float).reshape(cnt, k); pos += cnt * k
                out[name] = {p[0]: arr[:, n] for n, p in enumerate(props)}
                continue
            rows = {p[0]: [] for p in props}
            for _ in range(cnt):
                for p in props:
                    if len(p) == 2: rows[p[0]].append(float(toks[pos])); pos += 1
                    else:
                        m = int(toks[pos]); rows[p[0]].append([int(float(x)) for x in toks[pos + 1: pos + 1 + m]])
                        pos += 1 + m
            out[name] = rows
        return out
    off = j
    for name, cnt, props in elems:
        if all(len(p) == 2 for p in props):
            dt = np.dtype([(p[0], end + p[1]) for p in props])
            if off + cnt * dt.itemsize > len(data): die("PLY file is truncated")
            arr = np.frombuffer(data, dt, cnt, off); off += cnt * dt.itemsize
            out[name] = {p[0]: arr[p[0]].astype(float) for p in props}
            continue
        fields = []
        for p in props:
            if len(p) == 2: fields.append((p[0], end + p[1]))
            else: fields += [(p[0] + "#n", end + p[1]), (p[0], end + p[2], (3,))]
        dt = np.dtype(fields)
        arr, fast = None, off + cnt * dt.itemsize <= len(data)
        if fast:
            arr = np.frombuffer(data, dt, cnt, off)
            fast = all((arr[p[0] + "#n"] == 3).all() for p in props if len(p) == 3)
        if fast:
            out[name] = {p[0]: arr[p[0]] for p in props}; off += cnt * dt.itemsize
            continue
        rows = {p[0]: [] for p in props}
        try:
            for _ in range(cnt):
                for p in props:
                    if len(p) == 2:
                        rows[p[0]].append(struct.unpack_from(end + ST[p[1]], data, off)[0]); off += int(p[1][1])
                    else:
                        m = struct.unpack_from(end + ST[p[1]], data, off)[0]; off += int(p[1][1])
                        rows[p[0]].append(list(struct.unpack_from(f"{end}{m}{ST[p[2]]}", data, off)))
                        off += m * int(p[2][1])
        except struct.error:
            die("PLY file is truncated")
        out[name] = rows
    return out


def ply_scan(path):
    el = read_ply(path)
    v = el.get("vertex")
    if not v or not all(k in v for k in "xyz"): die("PLY has no x/y/z vertices")
    V = np.stack([np.asarray(v[k], float) for k in "xyz"], 1)
    col = None
    for names in (("red", "green", "blue"), ("r", "g", "b"), ("diffuse_red", "diffuse_green", "diffuse_blue")):
        if all(n in v for n in names):
            col = to_u8_rgb(*(np.asarray(v[n], float) for n in names)); break
    f = el.get("face") or {}
    key = next((k for k in ("vertex_indices", "vertex_index") if k in f), None)
    if not key or not len(f[key]):
        return points(V, col, up=None)
    fl = f[key]
    if isinstance(fl, np.ndarray):
        F = fl.astype(np.int64)
    else:
        F = np.array([(p[0], p[k], p[k + 1]) for p in fl for k in range(1, len(p) - 1)], np.int64).reshape(-1, 3)
    if not len(F): return points(V, col, up=None)
    if F.min() < 0 or F.max() >= len(V): die("face index out of range in PLY")
    if col is not None:
        return mesh(V[F], None, np.full(len(F), -1), (), {}, col.astype(float)[F], up=None, nv=len(V))
    return mesh(V[F], up=None, nv=len(V))


# ---------------------------------------------------------------- STL
def stl_scan(path):
    data = Path(path).read_bytes()
    if len(data) >= 84:
        n = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * n == len(data):
            rec = np.frombuffer(data, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), n, 84)
            return mesh(rec["v"].astype(float), up=None)
    v = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
    if not v or len(v) % 3: die("not a readable STL file")
    return mesh(np.array(v, float).reshape(-1, 3, 3), up=None)


# ---------------------------------------------------------------- text point clouds
def text_points_scan(path):
    lines = Path(path).read_text(errors="replace").splitlines()
    norm = [re.sub(r"[,;\t]", " ", ln).strip() for ln in lines]
    names, start = None, 0
    for i, ln in enumerate(norm[:50]):
        tok = ln.split()
        if not tok or tok[0].startswith(("#", "//")) and not re.match(r"^//?x$", tok[0].lower()):
            continue
        try:
            [float(x) for x in tok]
            if len(tok) == 1: continue                     # PTS point-count line
            start = i; break
        except ValueError:
            names = [t.lower().lstrip("/") for t in tok]; start = i + 1
    rows = [ln for ln in norm[start:] if ln and not ln.startswith("#")]
    A = parse_rows(rows)
    if A.ndim != 2 or A.shape[1] < 3: die("could not read x y z columns")
    k = A.shape[1]
    ix = [0, 1, 2]; ic = None
    if names and len(names) == k:
        pick = lambda *c: next((names.index(n) for n in c if n in names), None)
        xyz = [pick("x"), pick("y"), pick("z")]
        if None not in xyz: ix = xyz
        rgb = [pick("r", "red"), pick("g", "green"), pick("b", "blue")]
        if None not in rgb: ic = rgb
    elif k >= 6:
        # PTS: x y z intensity r g b ; XYZ: x y z r g b ; 9-10 columns: colour + normals either way.
        # Normals always contain negatives in a real room, colours never do.
        for cand in ([[4, 5, 6]] if k == 7 else [[3, 4, 5], [6, 7, 8], [7, 8, 9]]):
            if cand[-1] < k and (A[:, cand] >= 0).all() and (A[:, cand] <= 255).all():
                ic = cand; break
    col = None if ic is None else to_u8_rgb(*(A[:, c] for c in ic))
    return points(A[:, ix], col, up=None)


def pcd_scan(path):
    data = Path(path).read_bytes()
    hdr, off = {}, 0
    while off < len(data):
        e = data.find(b"\n", off)
        if e < 0: die("PCD header has no DATA line")
        t = data[off:e].decode("ascii", "replace").split(); off = e + 1
        if not t or t[0].startswith("#"): continue
        hdr[t[0].upper()] = t[1:]
        if t[0].upper() == "DATA": break
    fields = hdr.get("FIELDS", [])
    size = [int(s) for s in hdr.get("SIZE", [])]
    typ = hdr.get("TYPE", [])
    cnt = [int(c) for c in hdr.get("COUNT", ["1"] * len(fields))]
    n = int(hdr.get("POINTS", [0])[0]) or int(hdr["WIDTH"][0]) * int(hdr.get("HEIGHT", ["1"])[0])
    mode = hdr.get("DATA", ["?"])[0].lower()
    if not all(f in fields for f in "xyz"): die("PCD has no x y z fields")
    if mode == "binary_compressed":
        raise NeedsConvert("compressed PCD")
    cols = {}
    if mode == "ascii":
        A = parse_rows(data[off:].decode("ascii", "replace").splitlines()[:n])
        c = 0
        for f, k in zip(fields, cnt):
            cols[f] = A[:, c]; c += k
    elif mode == "binary":
        dt = np.dtype([(f + str(i), {"I": "<i", "U": "<u", "F": "<f"}[t] + str(s), (k,))
                       for i, (f, s, t, k) in enumerate(zip(fields, size, typ, cnt))])
        if off + n * dt.itemsize > len(data): die("PCD file is truncated")
        arr = np.frombuffer(data, dt, n, off)
        for i, f in enumerate(fields):
            cols[f] = arr[f + str(i)][:, 0]
    else:
        die(f"unsupported PCD DATA mode {mode}")
    col = None
    for f in ("rgb", "rgba"):
        if f in cols:
            v = np.asarray(cols[f])
            t = typ[fields.index(f)] if f in fields else "F"
            u = v.astype(np.float32).view(np.uint32) if t == "F" else v.astype(np.int64).astype(np.uint32)
            col = np.stack([(u >> 16) & 255, (u >> 8) & 255, u & 255], 1).astype(np.uint8); break
    return points(np.stack([np.asarray(cols[f], float) for f in "xyz"], 1), col, up=None)


# ---------------------------------------------------------------- LAS / LAZ / E57
LAS_RGB = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}


def las_scan(path):
    data = Path(path).read_bytes()
    if data[:4] != b"LASF" or len(data) < 227: die("not a LAS file")
    minor = data[25]
    pdo = struct.unpack_from("<I", data, 96)[0]
    fmt, rlen = data[104], struct.unpack_from("<H", data, 105)[0]
    if fmt & 0xC0:
        raise NeedsConvert("compressed LAS (LAZ)")
    if pdo < 227 or pdo > len(data) or rlen < 20:
        die("LAS header is damaged (point data offset or record length out of range)")
    n = struct.unpack_from("<I", data, 107)[0]
    if minor >= 4 and len(data) >= 255:
        n = n or struct.unpack_from("<Q", data, 247)[0]
    n = min(n, (len(data) - pdo) // max(rlen, 1))
    sc = np.array(struct.unpack_from("<3d", data, 131)); of = np.array(struct.unpack_from("<3d", data, 155))
    rec = np.ndarray((n, rlen), np.uint8, data, pdo)
    xyz = rec[:, :12].copy().view("<i4").astype(float) * sc + of
    col = None
    if fmt in LAS_RGB and LAS_RGB[fmt] + 6 <= rlen:
        o = LAS_RGB[fmt]
        c = rec[:, o: o + 6].copy().view("<u2").astype(float)
        col = to_u8_rgb(c[:, 0], c[:, 1], c[:, 2])
    return points(xyz, col, up="z", n_total=n)


def laz_scan(path):
    try:
        import laspy
    except ImportError:
        raise NeedsConvert("LAZ needs the optional laspy package")
    las = laspy.read(str(path))
    xyz = np.stack([np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)], 1)
    dims = set(las.point_format.dimension_names)
    col = to_u8_rgb(*(np.asarray(las[c], float) for c in ("red", "green", "blue"))) \
        if {"red", "green", "blue"} <= dims else None
    return points(xyz, col, up="z")


def e57_scan(path):
    try:
        import pye57
    except ImportError:
        raise NeedsConvert("E57 needs the optional pye57 package")
    e = pye57.E57(str(path))
    P, C = [], []
    for i in range(e.scan_count):
        d = e.read_scan(i, colors=True, ignore_missing_fields=True)
        P.append(np.stack([d["cartesianX"], d["cartesianY"], d["cartesianZ"]], 1))
        if "colorRed" in d: C.append(np.stack([d["colorRed"], d["colorGreen"], d["colorBlue"]], 1))
    col = np.concatenate(C) if len(C) == len(P) and C else None
    return points(np.concatenate(P), None if col is None else to_u8_rgb(col[:, 0], col[:, 1], col[:, 2]), up="z")


# ---------------------------------------------------------------- converters
BL_SCRIPT = """
import bpy, sys
src, dst, op = sys.argv[sys.argv.index('--') + 1:][:3]
if op == 'open':
    bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mod, name = op.split('.')
    getattr(getattr(bpy.ops, mod), name)(filepath=src)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_yup=True)
"""
SWIFT_SCRIPT = """import Foundation
import ModelIO
let a = CommandLine.arguments
let asset = MDLAsset(url: URL(fileURLWithPath: a[1]))
asset.loadTextures()
try asset.export(to: URL(fileURLWithPath: a[2]))
"""


def find_blender():
    for c in (os.environ.get("BLENDER"), shutil.which("blender"),
              "/Applications/Blender.app/Contents/MacOS/Blender"):
        if c and os.path.isfile(c) and os.access(c, os.X_OK): return c
    return None


def convert(path, ext, why):
    tmp = Path(tempfile.mkdtemp(prefix="fitout-"))
    try:
        bl = find_blender()
        if bl and ext in BLENDER_OPS:
            print(f"{why}: converting with Blender ({bl}) ...", flush=True)
            dst = tmp / "converted.glb"
            r = subprocess.run([bl, "-b", "--factory-startup", "--disable-autoexec", "--python-expr", BL_SCRIPT,
                                "--", str(Path(path).resolve()), str(dst), BLENDER_OPS[ext]],
                               capture_output=True, text=True, timeout=1800)
            if dst.is_file():
                s = gltf_scan(dst); s["via"] = "converted by Blender to Y-up glTF"; return s
            print("Blender conversion failed:\n" + (r.stdout + r.stderr)[-1500:])
        swift = shutil.which("swift")
        if sys.platform == "darwin" and swift and ext in MODELIO_EXT:
            print(f"{why}: converting with Apple Model I/O ...", flush=True)
            (tmp / "conv.swift").write_text(SWIFT_SCRIPT)
            dst = tmp / "converted.obj"
            r = subprocess.run([swift, str(tmp / "conv.swift"), str(Path(path).resolve()), str(dst)],
                               capture_output=True, text=True, timeout=1800)
            if dst.is_file():
                s = obj_scan(dst); s["via"] = "converted by Apple Model I/O"; return s
            print("Model I/O conversion failed:\n" + (r.stdout + r.stderr)[-1500:])
        hint = {".laz": 'python3 -m pip install "laspy[lazrs]"', ".e57": "python3 -m pip install pye57"}.get(ext)
        die(f"{Path(path).name}: {why}. "
            + (f"Install the reader with:  {hint}\n  or " if hint else "")
            + "install Blender (free, blender.org; fitout calls it automatically), or re-export the scan "
              "from your scanner app as GLB, OBJ, PLY or LAS.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- dispatch + normalisation
READERS = {".glb": gltf_scan, ".gltf": gltf_scan, ".obj": obj_scan, ".ply": ply_scan, ".stl": stl_scan,
           ".las": las_scan, ".laz": laz_scan, ".e57": e57_scan, ".pcd": pcd_scan,
           **{e: text_points_scan for e in (".xyz", ".pts", ".txt", ".csv", ".asc")}}


def tri_normals(tris):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-12)[:, None], 0.5 * a


def concentration(v):
    lo, hi = np.percentile(v, [1, 99])
    h = np.bincount(np.clip(((v - lo) / 0.02).astype(np.int64), 0, int((hi - lo) / 0.02) + 1)).astype(float)
    return (h ** 2).sum() / max(h.sum(), 1) ** 2


PLAUSIBLE_H = (2.1, 6.0)   # metres, floor to ceiling, for a room someone would fit out


# What a format's own spec or habit says, used only when the geometry can't decide.
UP_CONVENTION = {".glb": ("y", "glTF is Y-up by spec"), ".gltf": ("y", "glTF is Y-up by spec"),
                 ".obj": ("y", "OBJ is usually Y-up"), ".las": ("z", "LAS is Z-up by convention"),
                 ".laz": ("z", "LAZ is Z-up by convention"), ".e57": ("z", "E57 is Z-up by convention")}


def interior_area(s, n, a):
    """Area facing each axis away from its two extremes. Along the true up axis that is counters, tables,
    sills and toilet lids; along a horizontal one it is only the odd partition, so it settles closets and
    corridors where the floor and the end walls are about the same size."""
    c = s["tris"].mean(1)
    out = {}
    for k, i in (("y", 1), ("z", 2)):
        lo, hi = np.percentile(c[:, i], [1, 99]); pad = 0.05 * (hi - lo)
        m = (np.abs(n[:, i]) > 0.9) & (c[:, i] > lo + pad) & (c[:, i] < hi - pad)
        out[k] = float(a[m].sum())
    return out


def detect_up(s, ext=""):
    """'y' or 'z': the axis carrying the big horizontal planes (floor, ceiling).

    In a big room the floor and ceiling dwarf any one pair of walls. In a closet, washroom or corridor they
    don't: the end walls can out-area the floor. So when the evidence is close we fall back to which axis
    has a ceiling-height extent, then to the format's usual convention, and flag the call as ambiguous."""
    if s["kind"] == "mesh":
        v = s["tris"].reshape(-1, 3)
        n, a = tri_normals(s["tris"])
        ey, ez = a[np.abs(n[:, 1]) > 0.9].sum(), a[np.abs(n[:, 2]) > 0.9].sum()
        how, margin = f"horizontal-surface area Y {ey:.1f} m2 vs Z {ez:.1f} m2", 3.0
    else:
        v = s["pts"]
        if len(v) > 2_000_000: v = v[np.random.default_rng(3).choice(len(v), 2_000_000, replace=False)]
        ey, ez = concentration(v[:, 1]), concentration(v[:, 2])
        how, margin = f"height-histogram sharpness Y {ey:.4f} vs Z {ez:.4f}", 1.5
    pick = "z" if ez > ey else "y"
    if max(ey, ez) >= margin * max(min(ey, ez), 1e-12):
        return pick, how, False
    span = {k: float(np.percentile(v[:, i], 99) - np.percentile(v[:, i], 1)) for k, i in (("y", 1), ("z", 2))}
    big = max(span.values())                 # units are not known yet: read a big number as cm or mm
    span = {k: x * (1 if big < 60 else 0.01 if big < 6000 else 0.001) for k, x in span.items()}
    ok = [k for k in "yz" if PLAUSIBLE_H[0] <= span[k] <= PLAUSIBLE_H[1]]
    inner = interior_area(s, n, a) if s["kind"] == "mesh" else {"y": 0.0, "z": 0.0}
    hi_k = max(inner, key=inner.get)
    if len(ok) == 1:
        pick, why = ok[0], f"only {ok[0].upper()} spans a ceiling height ({span[ok[0]]:.2f} m)"
    elif inner[hi_k] > 0 and inner[hi_k] >= 2 * inner["y" if hi_k == "z" else "z"]:
        pick, why = hi_k, f"counters and tables face {hi_k.upper()} ({inner[hi_k]:.2f} vs {min(inner.values()):.2f} area units)"
    elif ext in UP_CONVENTION:
        pick, why = UP_CONVENTION[ext]
    else:
        why = "the larger score"
    return pick, f"{how}; too close to call, chose {pick.upper()}: {why}", True


def z_to_y(a):
    return np.stack([a[..., 0], a[..., 2], -a[..., 1]], -1)   # (X, Y, Z) Z-up -> (X, Z, -Y) Y-up


def load_scan(path, up="auto", units="auto"):
    p = Path(path)
    ext = p.suffix.lower()
    if not p.is_file(): die(f"no such file: {path}")
    if ext not in SUPPORTED:
        die(f"{p.name}: unknown scan format. Supported: {' '.join(SUPPORTED)}")
    try:
        s = READERS[ext](p) if ext in READERS else convert(p, ext, f"{ext} is not read natively")
    except NeedsConvert as e:
        s = convert(p, ext, str(e))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error, OSError, MemoryError,
            RecursionError, BufferError, Image.DecompressionBombError, subprocess.TimeoutExpired) as e:

        die(f"{p.name}: could not read ({type(e).__name__}: {e})")
    s["format"] = ext.lstrip(".")
    if up in ("y", "z"): s["up"], s["up_how"] = up, "set with --up"
    elif s["up"]: s["up_how"] = s.get("via") or {"y": "glTF is Y-up by spec", "z": "Z-up by format spec"}[s["up"]]
    else: s["up"], s["up_how"], s["up_ambiguous"] = detect_up(s, ext)
    if s["up"] == "z":
        if s["kind"] == "mesh": s["tris"] = z_to_y(s["tris"])
        else: s["pts"] = z_to_y(s["pts"])
    y = (s["tris"][:, :, 1].ravel() if s["kind"] == "mesh" else s["pts"][:, 1])
    ext_v = float(np.percentile(y, 99) - np.percentile(y, 1))
    if units == "auto":
        if ext_v > 1000: units, s["units_how"] = "mm", f"vertical extent {ext_v:.0f} units -> millimetres"
        elif ext_v > 100:
            die(f"the scan is {ext_v:.0f} units tall - not metres. Re-run with --units cm|mm|in|ft.")
        else: units, s["units_how"] = "m", "assumed metres (every scanner app we know exports metres)"
    else:
        s["units_how"] = "set with --units"
    k = UNITS[units]
    if k != 1.0:
        if s["kind"] == "mesh": s["tris"] = s["tris"] * k
        else: s["pts"] = s["pts"] * k
    s["units"] = units
    return s
