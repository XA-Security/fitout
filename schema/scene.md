# scene.json

One file describes the space. `viewer/build.mjs` turns it into a 3D walkthrough; `tools/plan_svg.py` turns it into a 2D plan. All lengths are metres.

**Coordinates.** Plan `x` runs east, plan `y` runs **south** (so a plan reads like an image, y down). Heights are `z`, metres above the floor. Polygons are lists of `[x, y]`. Every key is optional except `meta`; a missing list is treated as empty.

## meta

| key | meaning |
|---|---|
| `H` | ceiling height |
| `HD` | door head height |
| `SILL`, `HEAD` | window sill and head heights |
| `CTR_H`, `DESK_H` | counter and desk heights |
| `T` | ceiling tile size (0.6096 = 2 ft) |
| `title`, `caption`, `note` | text shown in the viewer (`title` also heads the 2D plan) |
| `accuracy` | the accuracy line printed under the 2D plan; a ±0.1 m default is used if missing |
| `north` | north-arrow rotation on the 2D plan, degrees clockwise (default 0, plan up) |
| `sun` | optional sun direction `[x, y, z]` |
| `brand` | optional: `decal`, `screen`, `mark` (image paths relative to the scene file), `accent` (hex), `screenBg` (hex) |

## Architecture

| key | item fields | notes |
|---|---|---|
| `floors` | `p` polygon, `c` plan tint, `r` finish colour in the 3D view (hex; defaults to `c`, then `#8f8b85`) | first is the base floor; later ones are room tints. In the 2D plan the overall dimension strings measure the floor polygons, the largest polygon is the shell, and each room label inside a smaller polygon gets that polygon's area. A scene with one floor polygon is a single room: it is both the shell and the room. |
| `prisms` | `p` polygon, `z0`, `z1`, `m` material, `k` kind, `s` state | walls, millwork, counters, anything extruded. `k`: `arch`, `furn`, `tall`, `glass`, `led`, `slab`. `s`: `new` (blue in 2D), `demo` (red dashed), `opt` (grey dashed). |
| `cyl` | `x`, `y`, `r`, `z0`, `z1` | round columns, drawn in the `column` material (an `m` here is ignored). For a square column use a prism with `m: "column"`; the takeoff counts both. |
| `glass` | `a`, `b` endpoints, `z0`, `z1`, `t` frame depth, `s`, `fr` [z0, z1] frosted band | glazed partitions |
| `doors` | `h` hinge, `o` closed leaf tip, `sw` swing direction unit vector, `a` open angle in degrees (default 70), `z1` height (default 2.13), `m` material, `s` | |
| `ceil` | `p` polygon, `o` grid origin, `c` colour, `base`, `n` name | ceiling zones |
| `pots` | `x`, `y`, `g` group, `acc` accent | pot lights |
| `paint` | `n` name, `a`, `b`, `nv` normal, `z0`, `z1`, `c` colour | feature walls |
| `logo` | `x`, `y`, `nv` normal, `w` width, `zc` centre height | wall decal from `meta.brand.decal`, never stretched |
| `led` | one strip `{a, b, z0, z1, n}` (`n` normal), or a list of them | LED lines, e.g. under a counter. The takeoff adds these to any `k: "led"` prisms and counts a strip once if a prism already draws the same run. |

Prism materials (`m`) the viewer knows: `ext`, `wall`, `column`, `frame`, `shaft`, `demo`, `millwork`, `counter`, `top`, `cap`, `dark`, `metal`, `shelf`, `pad`, `cooler`, `copier`, `copier2`, `cabinet`, `rug`, `winglass`, `led`, `slab`. Unknown names fall back to `wall`.

## Furniture

Items with `f` face a direction: `f` is a unit vector `[fx, fy]` in plan coordinates.

| key | fields |
|---|---|
| `chairs`, `lounges`, `armchairs`, `bistro` | `x`, `y`, `f` |
| `desks` | `r` rectangle `[x0, y0, x1, y1]` |
| `tables` | `r` rectangle, `rad` corner radius |
| `rounds` | `x`, `y`, `r`, `h`, `m` |
| `monitors` | `x`, `y`, `f` |
| `screens` | `a`, `b`, `f`, `z0`, `z1`, `d` depth, `cols`, `rows`, `img` (`off`, `feeds`, `logo`) |
| `plants` | `x`, `y`, `s` size |
| `mirrors` | `a`, `b`, `nv` normal, `z0`, `z1` |
| `cylm` | small cylinders: `c` [x, y, z], `r`, `r2`, `l` length, `m`, `ax` axis, `seg` (dumbbells, rails) |
| `labels` | `x`, `y`, `t` text, `s` subtitle, `pin` (stay exactly here) |

Room labels place themselves on the 2D plan and the DXF: each one starts at its `x`, `y` and moves up to 4 m, never out of its own room, to the nearest spot clear of furniture, walls, glass, door swings and the other labels. The room's area prints under it, as sq ft only when the full line will not fit. Put a label's `x`, `y` where you want it and the placer keeps it there if it is clear; set `"pin": true` to keep it there regardless. `place_labels()` in `tools/plan_svg.py` reports `clear: false` for any label that found no clear spot, so you can pin it, move it or shorten its subtitle.


## views

Named cameras. `pos` and `tgt` are `[x, y, z]` in plan coordinates (z is height). Optional: `fov` (default 50), `name` (defaults to the key), `ceil` (show the ceiling, default off), `labels` (show room labels, default on), `rcp` (reflected ceiling plan), `exp` (exposure, default 1). With no `views` at all the viewer makes an `overview` from the floor's extent.


```json
"views": {
  "overview": {"pos": [10.37, 16.01, 12.54], "tgt": [5.89, 3.64, 0.0], "fov": 38, "name": "Overview", "ceil": false, "labels": true},
  "corridor": {"pos": [11.45, 2.85, 1.6], "tgt": [3.0, 2.85, 1.35], "fov": 60, "name": "Corridor, looking west", "ceil": true, "labels": false}
}
```

In the page, `setView(name)` moves the camera, `setShot(true)` hides the UI for screenshots, and `renderNow()` forces a frame. For scripted moves, `setCam(pos, tgt, fov, {exp, ceil, labels})` places a free camera with the same `[x, y, z]` convention and renders before it returns; `media/reel/reel.html` tweens it frame by frame.

The worked example `examples/office-floor/src/scene.json` uses nearly every key.

## Sharing a slice

`tools/redact.py` cuts a scene down to one box before you share it:

```
python3 tools/redact.py scene.json slice.json --box X0 Y0 X1 Y1 [--rename OLD=NEW[|subtitle]] [--drop-label TEXT] [--title …] [--caption …] [--note …] [--no-seal]
```

Walls, glass, LED runs, floor and ceiling zones are clipped to the box. Furniture, doors, screens and labels outside it are dropped. Eye-level views outside it are dropped, and the overview is re-aimed at what's left. `--rename` changes a room label and the same word in view names. The cut edge gets a plain sealing wall unless you pass `--no-seal`. The script refuses a box that misses the floor, and checks the result for any coordinate left outside the box. `meta.note` and subtitles are copied as they are unless you pass `--note`, so read them before you share.


