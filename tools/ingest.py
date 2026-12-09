#!/usr/bin/env python3
"""ingest.py - turn a LiDAR room scan from any scanner app into floor-plan-like images.

Usage:
    python3 tools/ingest.py <scan file> <out_dir> [--px-per-m 50] [--slice 0.9 1.5]
                            [--cut 1.9] [--no-align] [--up auto|y|z] [--units auto|m|cm|mm|in|ft]

Scan formats: meshes .glb .gltf .obj .ply .stl; point clouds .ply .las .xyz .pts .txt .csv .pcd;
.laz/.e57 with an optional package; .usdz .usd .fbx .dae .abc .3ds .blend via Blender (or, for
USD/USDZ on a Mac, Apple Model I/O). See tools/scanio.py for the details.

Outputs (in <out_dir>):
    topdown.png  orthographic top-down COLOUR render (texture sampled). Everything more
                 than --cut metres above the floor is removed so the ceiling does not hide
                 the room; per pixel the highest surviving sample wins (z-buffer).
    slice.png    only geometry between floor+SLICE_LO and floor+SLICE_HI, dark on white.
                 Walls, glass mullions and tall furniture appear as lines: best image for
                 tracing walls.
    overlay.png  slice lines in strong colour over a faded topdown.
    scan.json    metadata plus the exact pixel -> plan-metre mapping (see "pixel_to_plan").
All PNGs carry a 1 m grid, a scale bar and a footer strip (the plan itself always starts at
the image top-left, so the footer never shifts the mapping).

Pure Python 3 + numpy + Pillow. Scan files are parsed by hand and treated as untrusted input.
Plan frame: x = east-ish (image right), y = south-ish (image down), metres, origin at the
image top-left corner, after the optional yaw alignment about the vertical axis.
"""
import argparse, json, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))   # works under python3 -I too
import scanio  # noqa: E402

SAMPLES_PER_PX = 6        # mean surface samples per pixel for a face-on surface
CHUNK = 3_000_000
PAD_M = 0.4               # empty margin around the footprint


# ---------------------------------------------------------------- analysis
def peak(heights, weights, lo, hi, bin_m=0.02, min_snr=None):
    """Strongest 10 cm-smoothed peak of an area histogram within [lo, hi]; returns refined height."""
    if hi <= lo: return None
    edges = np.arange(lo, hi + bin_m, bin_m)
    h, _ = np.histogram(heights, edges, weights=weights)
    if h.sum() <= 0: return None
    s = np.convolve(h, np.ones(5), "same")
    i = int(np.argmax(s))
    if min_snr and s[i] < min_snr * max(float(np.median(s)), 1e-9): return None
    sel = (heights >= edges[i] - 2 * bin_m) & (heights <= edges[i] + 3 * bin_m)
    return float(np.average(heights[sel], weights=weights[sel])) if sel.any() else float(edges[i])


def find_floor_ceiling(cent_y, ny, area):
    lo, hi = np.percentile(cent_y, 1), np.percentile(cent_y, 99)
    up, down = ny > 0.9, ny < -0.9
    floor = peak(cent_y[up], area[up], lo, lo + 0.4 * (hi - lo))
    if floor is None: floor = float(lo)
    ceil = peak(cent_y[down], area[down], max(floor + 1.8, lo + 0.5 * (hi - lo)), hi + 0.5)
    return floor, ceil


def dominant_yaw(nx, nz, area):
    """Angle (deg, in (-45,45]) of dominant horizontal normal direction modulo 90 degrees."""
    ang = np.arctan2(nz, nx)
    c, s = np.sum(area * np.cos(4 * ang)), np.sum(area * np.sin(4 * ang))
    th = np.degrees(np.arctan2(s, c)) / 4.0
    return 45.0 if th <= -45 else float(th)


def rot(th_deg):
    t = np.radians(th_deg); c, s = np.cos(t), np.sin(t)
    return np.array([[c, s], [-s, c]])   # (x,z) -> (x',z'), removes angle th


# ---------------------------------------------------------------- rasterisation
def render(tris, uvs, texid, imgs, base_col, R, org, wh, ppm, floor, cut, s_lo, s_hi, vcol=None):
    W, H = wh
    zbuf = np.full(W * H, -np.inf, np.float32)
    colour = np.zeros((W * H, 3), np.uint8)
    slice_cnt = np.zeros(W * H, np.int32)
    rng = np.random.default_rng(12345)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    area = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    n = np.floor(area * ppm * ppm * SAMPLES_PER_PX + rng.random(len(area))).astype(np.int64)
    ymin, ymax = tris[:, :, 1].min(1), tris[:, :, 1].max(1)
    top = max(floor + cut, floor + s_hi)
    n[(ymin > top) | (ymax < floor - 0.1)] = 0
    # No real surface needs more samples than covering the whole image face-on; a stray triangle kilometres
    # long would otherwise ask for billions. Triangles over CHUNK samples are split across chunks.
    n = np.minimum(n, W * H * SAMPLES_PER_PX)
    k = np.maximum(-(-n // CHUNK), 1)
    tid = np.repeat(np.arange(len(n)), k)
    n = np.repeat(n // k, k)
    cum = np.cumsum(n)
    lo = 0
    while lo < len(n):
        base = cum[lo - 1] if lo else 0
        hi = max(int(np.searchsorted(cum, base + CHUNK, "right")), lo + 1)
        ti = tid[np.repeat(np.arange(lo, hi), n[lo:hi])]; lo = hi
        if not len(ti): continue
        r1, r2 = rng.random(len(ti)), rng.random(len(ti))
        f = r1 + r2 > 1; r1[f], r2[f] = 1 - r1[f], 1 - r2[f]
        w = np.stack([1 - r1 - r2, r1, r2], 1)
        p = np.einsum("nk,nkc->nc", w, tris[ti])
        keep = (p[:, 1] >= floor - 0.05) & (p[:, 1] <= top)
        ti, w, p = ti[keep], w[keep], p[keep]
        xz = p[:, [0, 2]] @ R.T - org
        col_i, row_i = np.floor(xz * ppm).astype(np.int64).T
        ok = (col_i >= 0) & (col_i < W) & (row_i >= 0) & (row_i < H)
        ti, w, p, col_i, row_i = ti[ok], w[ok], p[ok], col_i[ok], row_i[ok]
        pix, y = row_i * W + col_i, p[:, 1]
        sl = (y >= floor + s_lo) & (y <= floor + s_hi)
        slice_cnt += np.bincount(pix[sl], minlength=W * H).astype(np.int32)
        k = y <= floor + cut
        ti, w, pix, y = ti[k], w[k], pix[k], y[k]
        uv = np.einsum("nk,nkc->nc", w, uvs[ti])
        c = np.zeros((len(ti), 3), np.uint8)
        tx = texid[ti]
        for t in np.unique(tx):
            m = tx == t
            if t >= 0:
                im = imgs[t]; h_, w_ = im.shape[:2]
                px = np.clip((uv[m, 0] % 1.0) * w_, 0, w_ - 1).astype(np.int64)
                py = np.clip((uv[m, 1] % 1.0) * h_, 0, h_ - 1).astype(np.int64)  # v=0 is top row
                c[m] = im[py, px]
            elif t == -1:                             # per-vertex colour
                c[m] = np.clip(np.einsum("nk,nkc->nc", w[m], vcol[ti[m]]), 0, 255).astype(np.uint8)
            else:
                c[m] = base_col[t]
        o = np.argsort(y, kind="stable")          # ascending: last write = highest
        zc = np.full(W * H, -np.inf, np.float32); cc = np.zeros((W * H, 3), np.uint8)
        zc[pix[o]] = y[o]; cc[pix[o]] = c[o]
        better = zc > zbuf
        zbuf[better] = zc[better]; colour[better] = cc[better]
    return zbuf.reshape(H, W), colour.reshape(H, W, 3), slice_cnt.reshape(H, W)


def fill_holes(img, hit, passes=2):
    """Fill isolated empty pixels from the mean of their filled 3x3 neighbours."""
    img, hit = img.astype(np.float32), hit.copy()
    for _ in range(passes):
        acc, cnt = np.zeros_like(img), np.zeros(hit.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == dy == 0: continue
                sh = np.roll(np.roll(hit, dy, 0), dx, 1)
                acc += np.roll(np.roll(img * hit[..., None], dy, 0), dx, 1); cnt += sh
        fill = ~hit & (cnt >= 4)
        img[fill] = acc[fill] / cnt[fill][:, None]; hit = hit | fill
    return img.astype(np.uint8), hit


# ---------------------------------------------------------------- point clouds
def point_floor_ceiling(y):
    if len(y) > 5_000_000: y = y[np.random.default_rng(5).choice(len(y), 5_000_000, replace=False)]
    lo, hi = np.percentile(y, 1), np.percentile(y, 99)
    w = np.ones(len(y))
    floor = peak(y, w, lo, lo + 0.4 * (hi - lo))
    if floor is None: floor = float(lo)
    ceil = peak(y, w, max(floor + 1.8, lo + 0.5 * (hi - lo)), hi + 0.5, min_snr=3)
    return floor, ceil


def point_yaw(xz):
    """Rotation (deg) that makes wall points stack into the sharpest 5 cm columns along both axes."""
    if len(xz) > 200_000: xz = xz[np.random.default_rng(9).choice(len(xz), 200_000, replace=False)]
    xz = xz - xz.mean(0)
    def score(th):
        q = xz @ rot(th).T
        return sum(float((np.bincount(((v - v.min()) / 0.05).astype(np.int64)).astype(float) ** 2).sum())
                   for v in q.T)
    best = max(np.arange(-45, 45, 0.5), key=score)
    best = max(np.arange(best - 0.5, best + 0.5001, 0.05), key=score)
    best = (best + 45) % 90 - 45
    return 45.0 if best <= -45 else round(float(best), 4)


def render_points(pts, col, R, org, wh, ppm, floor, cut, s_lo, s_hi):
    W, H = wh
    zbuf = np.full(W * H, -np.inf, np.float32)
    colour = np.zeros((W * H, 3), np.uint8)
    slice_cnt = np.zeros(W * H, np.int32)
    top = max(floor + cut, floor + s_hi)
    for lo in range(0, len(pts), CHUNK):
        p = pts[lo: lo + CHUNK]
        keep = (p[:, 1] >= floor - 0.05) & (p[:, 1] <= top)
        p = p[keep]
        c = None if col is None else col[lo: lo + CHUNK][keep]
        col_i, row_i = np.floor((p[:, [0, 2]] @ R.T - org) * ppm).astype(np.int64).T
        ok = (col_i >= 0) & (col_i < W) & (row_i >= 0) & (row_i < H)
        pix, y = row_i[ok] * W + col_i[ok], p[ok, 1]
        if c is not None: c = c[ok]
        sl = (y >= floor + s_lo) & (y <= floor + s_hi)
        slice_cnt += np.bincount(pix[sl], minlength=W * H).astype(np.int32)
        k = y <= floor + cut
        pix, y = pix[k], y[k]
        if c is None:                                 # no colour in the scan: shade by height
            g = np.clip(90 + 140 * (y - floor) / cut, 0, 255).astype(np.uint8)
            c = np.stack([g, g, g], 1)
        else:
            c = c[k]
        o = np.argsort(y, kind="stable")
        zc = np.full(W * H, -np.inf, np.float32); cc = np.zeros((W * H, 3), np.uint8)
        zc[pix[o]] = y[o]; cc[pix[o]] = c[o]
        better = zc > zbuf
        zbuf[better] = zc[better]; colour[better] = cc[better]
    return zbuf.reshape(H, W), colour.reshape(H, W, 3), slice_cnt.reshape(H, W)


def neighbours(mask):
    n = np.zeros(mask.shape, np.int32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx or dy: n += np.roll(np.roll(mask, dy, 0), dx, 1)
    return n


# ---------------------------------------------------------------- decoration
FONTS = ("/System/Library/Fonts/Helvetica.ttc", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "arial.ttf", "C:/Windows/Fonts/arial.ttf")


def font(sz):
    for f in FONTS:
        try: return ImageFont.truetype(f, sz)
        except Exception: pass
    try: return ImageFont.load_default(size=sz)
    except TypeError: return ImageFont.load_default()


def decorate(arr, ppm, footer, mode):
    H, W = arr.shape[:2]
    a = arr.astype(np.float32)
    xs = np.round(np.arange(0, W, ppm)).astype(int); ys = np.round(np.arange(0, H, ppm)).astype(int)
    for i, x in enumerate(xs):
        strong = i % 5 == 0
        if mode == "slice": a[:, x] = np.minimum(a[:, x], 190 if strong else 222)
        else: a[:, x] = a[:, x] * (0.6 if strong else 0.75) + 255 * (0.4 if strong else 0.25)
    for i, y in enumerate(ys):
        strong = i % 5 == 0
        if mode == "slice": a[y, :] = np.minimum(a[y, :], 190 if strong else 222)
        else: a[y, :] = a[y, :] * (0.6 if strong else 0.75) + 255 * (0.4 if strong else 0.25)
    strip = 70
    out = Image.new("RGB", (W, H + strip), "white")
    out.paste(Image.fromarray(a.clip(0, 255).astype(np.uint8)), (0, 0))
    d = ImageDraw.Draw(out)
    d.line([(0, H), (W, H)], fill=(120, 120, 120))
    bar = next((m for m in (10, 5, 2, 1) if m * ppm <= W / 3), 1)
    x0, y0, f = 14, H + 12, font(13)
    for i in range(bar):
        d.rectangle([x0 + i * ppm, y0, x0 + (i + 1) * ppm, y0 + 8], fill="black" if i % 2 == 0 else "white", outline="black")
    d.text((x0, y0 + 11), "0", fill="black", font=f)
    d.text((x0 + bar * ppm - 6, y0 + 11), f"{bar} m", fill="black", font=f)
    d.text((x0, y0 + 36), footer, fill=(60, 60, 60), font=f)
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="LiDAR room scan (any common format) -> floor-plan images")
    ap.add_argument("scan", help="scan file: " + " ".join(scanio.SUPPORTED))
    ap.add_argument("out_dir")
    ap.add_argument("--px-per-m", type=float, default=50)
    ap.add_argument("--slice", type=float, nargs=2, default=[0.9, 1.5], metavar=("LO", "HI"))
    ap.add_argument("--cut", type=float, default=1.9)
    ap.add_argument("--no-align", action="store_true")
    ap.add_argument("--up", choices=["auto", "y", "z"], default="auto",
                    help="which scan axis points up (default: from the format, else detected)")
    ap.add_argument("--units", choices=["auto", *scanio.UNITS], default="auto",
                    help="scan units (default: metres; millimetres detected)")
    a = ap.parse_args()
    t0, ppm = time.time(), a.px_per_m
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    s = scanio.load_scan(a.scan, a.up, a.units)
    name = Path(a.scan).name

    if s["kind"] == "mesh":
        tris, uvs, texid, imgs, base_col, nv = s["tris"], s["uvs"], s["texid"], s["imgs"], s["base_col"], s["nv"]
        nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        area = 0.5 * np.linalg.norm(nrm, axis=1)
        nrm = nrm / np.maximum(2 * area, 1e-12)[:, None]
        cent = tris.mean(1)
        lo_, hi_ = np.percentile(cent[:, 1], [1, 99])
        low = cent[:, 1] < lo_ + 0.4 * (hi_ - lo_)
        if area[low & (nrm[:, 1] < -0.9)].sum() > area[low & (nrm[:, 1] > 0.9)].sum():
            nrm = -nrm; print("note: faces are wound inside-out; normals flipped")
        floor, ceil = find_floor_ceiling(cent[:, 1], nrm[:, 1], area)
        yaw = 0.0
        if not a.no_align:
            wall = (np.abs(nrm[:, 1]) < 0.3) & (cent[:, 1] > floor + 0.1) & (cent[:, 1] < floor + a.cut)
            if wall.any(): yaw = dominant_yaw(nrm[wall, 0], nrm[wall, 2], area[wall])
        R = rot(yaw)
        # footprint bbox: area-weighted 0.3..99.7 percentile of centroids of tris in the cut range
        band = (tris[:, :, 1].max(1) > floor) & (tris[:, :, 1].min(1) < floor + a.cut)
        if not band.any():
            scanio.die(f"no geometry between the floor and {a.cut} m above it - check --up and --units")
        c2 = cent[band][:, [0, 2]] @ R.T; wb = area[band]
        def wpct(v, p):
            o = np.argsort(v); cw = np.cumsum(wb[o]); return v[o][np.searchsorted(cw, p / 100 * cw[-1])]
        x_lo, x_hi = wpct(c2[:, 0], 0.3), wpct(c2[:, 0], 99.7)
        z_lo, z_hi = wpct(c2[:, 1], 0.3), wpct(c2[:, 1], 99.7)
    else:
        pts, pcol = s["pts"], s["col"]
        floor, ceil = point_floor_ceiling(pts[:, 1])
        wall = (pts[:, 1] > floor + 0.1) & (pts[:, 1] < floor + a.cut)
        yaw = point_yaw(pts[wall][:, [0, 2]]) if not a.no_align and wall.sum() > 1000 else 0.0
        R = rot(yaw)
        band = (pts[:, 1] > floor - 0.05) & (pts[:, 1] < floor + a.cut)
        c2 = pts[band if band.sum() > 100 else slice(None)][:, [0, 2]] @ R.T
        x_lo, x_hi = np.percentile(c2[:, 0], [0.3, 99.7])
        z_lo, z_hi = np.percentile(c2[:, 1], [0.3, 99.7])

    org = np.array([x_lo - PAD_M, z_lo - PAD_M])
    wm, hm = x_hi - x_lo + 2 * PAD_M, z_hi - z_lo + 2 * PAD_M
    W, H = int(np.ceil(wm * ppm)), int(np.ceil(hm * ppm))
    if W * H > 60_000_000:
        scanio.die(f"plan would be {W}x{H} px - wrong --units, or lower --px-per-m")

    if s["kind"] == "mesh":
        zb, col, sc = render(tris, uvs, texid, imgs, base_col, R, org, (W, H), ppm,
                             floor, a.cut, a.slice[0], a.slice[1], s["vcol"])
        hit = np.isfinite(zb)
        col, hit = fill_holes(col, hit)
        line = sc >= 1
    else:
        zb, col, sc = render_points(pts, pcol, R, org, (W, H), ppm, floor, a.cut, a.slice[0], a.slice[1])
        hit = np.isfinite(zb)
        col, hit = fill_holes(col, hit, passes=4)
        line = sc >= 1
        line &= neighbours(line) >= 1                 # drop lone stray points
    top = np.where(hit[..., None], col, 235).astype(np.uint8)
    foot = (f"{ppm:g} px/m | 1 m grid (every 5th darker) | floor y={floor:.2f} | "
            f"plan x east-ish, y south-ish, origin top-left | yaw {yaw:.2f} deg | phone scan: about +/-0.1 m")

    decorate(top, ppm, foot + f" | cut {a.cut} m", "top").save(out / "topdown.png")
    sl = np.full((H, W, 3), 255, np.uint8); sl[line] = (25, 25, 25)
    decorate(sl, ppm, foot + f" | slice {a.slice[0]}-{a.slice[1]} m", "slice").save(out / "slice.png")
    ov = (top.astype(np.float32) * 0.45 + 255 * 0.55).astype(np.uint8)
    thick = line.copy()
    thick[1:] |= line[:-1]; thick[:-1] |= line[1:]; thick[:, 1:] |= line[:, :-1]; thick[:, :-1] |= line[:, 1:]
    ov[thick] = (230, 20, 60)
    decorate(ov, ppm, foot + " | red = slice", "top").save(out / "overlay.png")

    counts = ({"vertices": nv, "triangles": int(len(tris))} if s["kind"] == "mesh"
              else {"points": s["n_total"], "points_used": int(len(pts))})
    meta = {
        "source": name, "source_format": s["format"], "scan_kind": s["kind"],
        "px_per_m": ppm, "units": "metres",
        "input_units": {"unit": s["units"], "how": s["units_how"]},
        "up_axis": {"source": s["up"].upper(), "detected_by": s["up_how"], "ambiguous": bool(s.get("up_ambiguous"))},
        "floor_y": round(floor, 4), "ceiling_y": None if ceil is None else round(ceil, 4),
        "ceiling_height_m": None if ceil is None else round(ceil - floor, 3),
        "yaw_deg": round(yaw, 4), "aligned": not a.no_align,
        "slice_m": a.slice, "cut_m": a.cut,
        "bbox_m": {"x_min": round(float(x_lo - org[0]), 3), "x_max": round(float(x_hi - org[0]), 3),
                   "y_min": round(float(z_lo - org[1]), 3), "y_max": round(float(z_hi - org[1]), 3),
                   "width": round(float(x_hi - x_lo), 3), "height": round(float(z_hi - z_lo), 3),
                   "note": "plan metres; padded by pad_m on every side inside the image"},
        "pad_m": PAD_M,
        "image": {"width_px": W, "plan_height_px": H, "file_height_px": H + 70,
                  "note": "bottom 70 px is a footer strip outside the plan; rows >= plan_height_px are not plan"},
        "pixel_to_plan": {
            "formula": "x_m = col / px_per_m ; y_m = row / px_per_m  (col,row = continuous pixel coords, "
                       "integer = pixel top-left corner; add 0.5 to col,row for a pixel centre)",
            "affine_2x3": [[1 / ppm, 0, 0], [0, 1 / ppm, 0]]},
        "plan_to_pixel": {"formula": "col = x_m * px_per_m ; row = y_m * px_per_m"},
        "scan_to_plan": {
            "formula": "[x_m, y_m] = Rot * [X, Z] - origin ; X,Z = horizontal scan coords in metres after "
                       "normalising to Y-up" + (" (Z-up file: X,Y,Z -> X,Z,-Y)" if s["up"] == "z" else ""),
            "Rot_2x2": R.tolist(), "origin_m": org.tolist(),
            "note": "plan x = rotated scan X, plan y = rotated scan Z (looking down, not mirrored)"},
        "counts": counts,
    }
    (out / "scan.json").write_text(json.dumps(meta, indent=2))
    if s["kind"] == "mesh":
        print(f"{name}: {nv:,} vertices, {len(tris):,} triangles, {len(imgs)} textures")
    else:
        print(f"{name}: {s['n_total']:,} points ({len(pts):,} used), "
              f"{'colour' if pcol is not None else 'no colour (shaded by height)'}")
    print(f"read as {s['format'].upper()} {s['kind']}, up = {s['up'].upper()} ({s['up_how']}), "
          f"units = {s['units']} ({s['units_how']})")
    print(f"floor y = {floor:.3f} m   ceiling y = {ceil if ceil is None else round(ceil, 3)}"
          f"   clear height = {'?' if ceil is None else f'{ceil - floor:.2f} m'}")
    print(f"yaw applied = {yaw:.2f} deg   footprint (bbox) = {x_hi - x_lo:.2f} x {z_hi - z_lo:.2f} m")
    print(f"images {W}x{H} px at {ppm:g} px/m -> {out}   runtime {time.time() - t0:.1f} s")
    if s.get("up_ambiguous"):
        print(f"WARNING: up axis was a close call ({s['up_how']}). Open topdown.png: if it shows a wall "
              f"instead of a floor plan, re-run with --up {'z' if s['up'] == 'y' else 'y'}.")
    if ceil is None:
        print("warning: no ceiling found (not scanned?) - tape-measure the clear height")
    elif not 2.0 <= ceil - floor <= 6.0:
        print(f"warning: clear height {ceil - floor:.2f} m is unusual - check --units / --up, and tape-measure first")


if __name__ == "__main__":
    main()
