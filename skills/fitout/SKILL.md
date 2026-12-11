---
name: fitout
description: Turn a room scan from any LiDAR scanning app (GLB, glTF, OBJ, PLY, STL, USDZ, FBX, LAS, LAZ, E57, PTS, XYZ, PCD), a leasing brochure or a marked-up PDF into a measured floor plan, test-fits, a 3D walkthrough and "will it fit?" checks. Use when someone hands you a scan of a room or office, asks which scanning app to use, asks for a floor plan, an office layout or test-fit, asks whether furniture, appliances, a shower or a washer/dryer will fit somewhere, or sends a plan with red/blue pen markups to redraw.
---

# fitout: measured, not imagined

You are turning messy real-world inputs into a plan someone can make decisions from. The user is usually a business owner or tenant, not an architect. They will sketch on your output, change their mind and ask "does it work?". Your job is to measure honestly, draw clearly and say plainly what fits, what is tight and what doesn't.

## Setup (once per session)

- **Find the tools.** The plugin root is `${CLAUDE_PLUGIN_ROOT}` when installed as a plugin. Otherwise it is two folders up from this skill's base directory (`skills/fitout/` sits inside it). Below, `$FITOUT` means that root. Write outputs in the user's working folder, never inside the plugin.
- **Check Python.** `python3 -c "import numpy, PIL"`. If that fails, run `python3 -m pip install numpy Pillow` (ask first if the user's environment looks managed).
- **The 3D viewer needs only Node.** The three.js bundle ships prebuilt in `viewer/dist/`; there is no npm install for the walkthrough. PNG stills need puppeteer.

## The rules that make it trustworthy

1. **Every dimension and every fit verdict carries its error bar.** A phone scan is good to about ±0.1 m. A brochure scaled against the scan is the same or worse. Say so on the drawing and in your answer, every time: "about 1.45 m (±0.1 m), tape-measure before you buy".
2. **Measure locally.** Phone scans drift: ours bowed about 20 cm over 30 m. Take each room wall to wall, not from one end of the scan to the other.
3. **Name the deciding dimension.** "Fits" is not an answer. "Fits if the back wall is 1.44 m or more; the scan says about 1.4–1.5, so it's a coin flip" is.
4. **Grade, don't cheerlead.** Use `yes` / `snug` / `tight` / `no` per requirement, with the reason. If the math doesn't work, lead with that.
5. **Respect the user's constraints over your own ideas.** If they say "cheap cheap" or "don't rebuild existing rooms", every revision reuses walls, and you only add what's needed. New work is drawn in blue, demolition in red dashed.
6. **Sizes you didn't measure come from `catalog/fixtures.json` and are labelled "typical, check the spec sheet".** Never present a typical appliance size as the user's model.
7. **No building-code claims.** You can flag things to check (egress, plumbing, ventilation, fire separation), but you never certify them.

## The method

### 0. If they haven't scanned yet: choose a scanner
Any LiDAR scanning app works; fitout reads the file, whatever the app. Recommend what they already have. If they have nothing, suggest a LiDAR iPhone Pro or iPad Pro with a free app. We used Polycam's free tier, which exports GLB. Scaniverse is free and exports several formats. Export menus and paid tiers change, so tell them to pick whichever format from the list below the app offers for free. Phones without LiDAR (photogrammetry) work, but their scale is less reliable: have them tape one wall and compare.

Scanning tips worth passing on: walk slowly, phone at chest height facing the walls, get every corner, open the doors between rooms, and scan the whole floor in one session (separate scans don't share coordinates).

### 1. Ingest the scan

```
python3 "$FITOUT/tools/ingest.py" <scan file> scan/ [--px-per-m 50]
```

It reads these with nothing to install beyond numpy and Pillow:
- meshes: `.glb .gltf .obj` (with `.mtl` and textures) `.ply .stl`
- point clouds: `.ply .las .pts .xyz .txt .csv .asc .pcd`

and these once the extra piece is there:
- `.laz` with `pip install "laspy[lazrs]"`, `.e57` with `pip install pye57`
- `.usdz .usd .usda .usdc .abc .fbx .dae .3ds .blend` (and Draco-compressed GLB) through Blender if it is installed; on a Mac, `.usdz/.usd/.abc` fall back to Apple's Model I/O.

If it can't read a file it says exactly what to install, or which format to re-export. Pass on that advice; don't improvise a converter.

Read the "read as …" line it prints. Up axis and units come from the format where the format defines them; otherwise they are detected, and the line says which. Sanity-check the clear height it prints (offices are usually 2.4–3.5 m). It warns if the height is implausible; then re-run with `--up y|z` or `--units m|cm|mm|in|ft` and say what you changed. In a closet, washroom or corridor the walls can out-area the floor, so the up axis may be a close call: the line then says "too close to call" and why it chose. Open `topdown.png` before going on. If it shows a wall face-on instead of a floor, re-run with the other `--up`.

You get four files:
- `topdown.png`: colour, ceiling removed. Use it to identify what things are (glass, millwork, columns).
- `slice.png`: only geometry 0.9–1.5 m above the floor, which shows walls best. Trace walls from this one.
- `overlay.png`: the slice drawn in red over the top-down.
- `scan.json`: the pixel-to-metre mapping, floor and ceiling heights, the rotation applied and how the file was read.

Look at all three images. Point clouds give a speckled top-down and a noisier slice; trace the dominant lines.

### 2. Draw the measured existing plan first
Before any layout, show the user what is there: walls, doors with swings, glazing, columns, rooms with clear sizes and areas, and overall dimensions. List anything you couldn't see as "verify on site". Where the scan is ambiguous (a wall that shows only as sparse points in the slice, possible glass, a doorway read from a gap), draw your best reading as `s: "opt"` (grey dashed) and name it on the "verify on site" list. Where the scan simply stops, leave the edge open: never close it with a wall you didn't see. Write the geometry once, as a Python generator or as `scene.json` (see `$FITOUT/schema/scene.md`), so the 2D plan and 3D model never disagree.

```
python3 "$FITOUT/tools/plan_svg.py" scene.json plan.svg --html plan.html
```

`plan.html` opens in any browser and prints to PDF; that is the copy people mark up.

### 3. Map their wish list onto it
For each room they asked for, give where it lands, its clear size, and a fit grade with the reason (seat counts, desk counts, door positions). Put this table on the plan page; it's what they'll print and scribble on.

### 4. The markup loop
Users answer with pen on a PDF or a photo of the screen. Read it carefully and say back what you understood before redrawing:
- Red line = delete this wall. Blue line = door or opening. Handwritten names = move the room here.
- Arrows and loose shapes are intent, not geometry. Snap them to the measured walls and tell the user what you snapped.
- If a mark is ambiguous, draw your best reading and list the ambiguity. Don't stall.

Each round: an updated plan, a short list of the building work it implies (walls new and removed, doors, glass), and the fit table again.

### 5. 3D walkthrough
Emit `scene.json` from the same geometry, then:

```
node "$FITOUT/viewer/build.mjs" scene.json walkthrough.html          # one self-contained file, opens offline
node "$FITOUT/viewer/shoot.cjs" walkthrough.html stills all          # optional PNG stills (needs puppeteer: npm install puppeteer, in this folder or the plugin's)
```

Add named camera `views` for the rooms people will ask about (arrival, each key room, a top-down). The walkthrough is a single HTML file, so it can be emailed or hosted as-is.

### 6. Will it fit?
For a single nook or room (often scaled off a leasing brochure), write a fit spec and render it:

```
python3 "$FITOUT/tools/fit_sketch.py" spec.json fit.png
```

To scale a brochure:
1. Find a room you've measured in the scan that also appears on the brochure.
2. Take pixels per metre from that room.
3. Say what you scaled against.

Draw the fixtures from the catalog with their clearances (loading space, door swing, walkway), and give a verdict that names the tightest dimension. When it doesn't fit, offer the next-best option: a compact stack instead of full-size, a custom shower base, or taking a slice off the room next door.

### 7. Hand it to the architect and the contractor
When the layout is settled, export it for the people who will price and draw it:

```
python3 "$FITOUT/tools/plan_dxf.py" scene.json plan.dxf              # --units mm (default), m, in or ft
python3 "$FITOUT/tools/takeoff.py" scene.json --md takeoff.md --csv takeoff.csv
```

- `plan.dxf` opens in AutoCAD, BricsCAD, LibreCAD, DraftSight, Revit and SketchUp: AIA-style layers (A-WALL, A-WALL-NEW, A-WALL-DEMO, A-GLAZ, A-DOOR, A-FURN, A-FURN-NEW…), true scale, north up, the accuracy line on the drawing. It is a starting underlay for the architect, not a construction set.
- `takeoff.md` / `.csv` lists room areas, paintable wall, flooring, new wall length with drywall sheets, studs and track, new millwork and counters (as a run, not as drywall), walls to remove, doors by width, ceiling tiles (full and cut) and pot lights. Every measured quantity carries a ± worked from the scan's ±0.1 m. Say "order to the high number" when you quote it.
- Name walls, doors and columns properly in scene.json (`s: new / demo`, `m: column`) before exporting; the takeoff counts what the scene says.

### 8. Sharing it outside the team
A whole-floor plan shows where the entrance is, which room holds what and how people move. Before anything leaves the building (a portfolio, a public repo, a post), cut a slice:

```
python3 "$FITOUT/tools/redact.py" scene.json slice.json --box X0 Y0 X1 Y1 --rename "Server=Storage" --drop-label "Safe"
```

Everything outside the box goes and the cut edge is sealed with a plain wall. It only removes and renames, so read the slice's labels, notes and view names by eye before sharing, then build the walkthrough, plan and takeoff from `slice.json`, never from the full scene.

## Output checklist
- Every drawing shows a scale bar, overall dimensions and the accuracy line. Set it once: `meta.accuracy` in scene.json for the plan, `accuracy` in each fit spec (both have a safe default).
- Every answer that says "fits" also says ±0.1 m and "tape-measure first".
- The user's own words for rooms are used on the plan.
- The plan, 3D model and fit sketches come from one geometry source.

See `$FITOUT/examples/office-floor/process/` for a real run, start to finish, with the actual prompts and sketches.
