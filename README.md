<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="media/logo/wordmark.svg">
    <img alt="fitout" src="media/logo/wordmark-on-light.svg" width="300">
  </picture>
</h1>

<p align="center"><strong>Measured, not imagined.</strong></p>

<p align="center">
  <a href="https://xa-security.github.io/fitout/walkthrough.html"><strong>Open the live 3D example</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/XA-Security/fitout/actions/workflows/test.yml"><img alt="tests" src="https://github.com/XA-Security/fitout/actions/workflows/test.yml/badge.svg"></a>
</p>

Scan a room with your phone. Hand the file to Claude. You get back a measured floor plan, test-fits drawn from your own napkin sketches, a 3D walkthrough you can email, a CAD file for the architect, a quantity takeoff for the contractor, and straight answers to "will it fit?". Each one has its error bar printed on it.

![fitout: from a phone scan to a furnished 3D walkthrough](media/fitout-reel.gif)

With sound: [the 95-second cut](https://github.com/XA-Security/fitout/releases/download/v0.2.0/fitout-reel-short.mp4) or [the full three-minute walkthrough](https://github.com/XA-Security/fitout/releases/download/v0.2.0/fitout-reel.mp4). The voice is AI-generated; the prompts, pictures and answers are the real ones.

You don't need CAD, an architect for the first pass, or a subscription. We used the free Polycam app, exported the free file it offered (GLB), and dragged it into Claude Code. Any LiDAR scanning app works: fitout reads GLB, OBJ, PLY, STL, USDZ, FBX, LAS, LAZ, E57, PTS, XYZ and PCD ([choose your scanner](#choose-your-scanner)).

## Try it in 60 seconds

**[Open the finished example in your browser](https://xa-security.github.io/fitout/walkthrough.html)**, or its [floor plan](https://xa-security.github.io/fitout/plan.html). The walkthrough is one self-contained HTML file: drag to look around, click the named views, and toggle the ceiling. To run it offline, with nothing to install:

```
git clone https://github.com/XA-Security/fitout && cd fitout
open examples/office-wing/out/walkthrough.html
```

To run it from the scan up, install the plugin in Claude Code and hand it our scan, cropped to the wing:


```
/plugin marketplace add XA-Security/fitout
/plugin install fitout@fitout
```

> Make me a measured floor plan from examples/office-wing/input/scan.glb. I want an office with 4 desks, an 8-seat huddle room and a small gym.

## What we actually did

We were weighing a move to a smaller office with more daylight. This is how the plan got made: ten prompts, three napkin markups, one phone scan, and the odd "continue".

This is our own office, so the 3D model, the DXF and the takeoff cover **one wing** of the floor, cut out of the full scene with [`tools/redact.py`](#share-a-slice-not-your-floor). The whole floor appears only as the page we drew on in pen, and the landlord's plan only as a crop around the shared core and the closet. The prompts, each markup and the fit checks are in [`examples/office-wing/process/`](examples/office-wing/process/), word for word apart from what we marked as cut.

![Six steps from the worked example: napkin sketch, the test-fit drawn from it, pen markup, red-and-blue markup, 3D walkthrough, washer-and-dryer fit](media/storyboard.png)

| You give it | It gives you back |
|---|---|
| A phone LiDAR scan and a wish list: *"Boardroom - 20 seats, [Private] Office - 1 desk … Huddle Room - 8 seats, Ops Office - 4 desks"* | A measured plan of what's there: walls, doors, glass, columns and clear room sizes. Each room on the wish list is placed and graded yes / snug / tight. |
| Its own plan back, printed and scribbled on: *"I was thinking more like this. Does it work?"* | A test-fit to scale, with the building work it implies, and a straight verdict: it beats the first test-fit, but the boardroom seats 16 at the table, not 20. |
| A constraint: *"The goal is not to rebuild existing rooms. cheap cheap!"* | A revision that moves the rooms into the walls already there. |
| Two more markups, the last a phone photo of the screen: *"red lines is delete wall. blue is door. can you render this out in 3d now?"* | A 3D model of the final layout, plus a DXF and a takeoff: in this wing, 49.3 m of existing wall kept, 11 m new, 4.3 m out. |
| *"a small bistro table in the kitchenette … 4 desks along the windows, a tv on one of the walls … make the spare a small gym … make huddle soundproof as a build note"* | A furnished walkthrough, one HTML file that opens offline. |
| The landlord's plan, a low-res picture with no dimensions, one room circled: *"if we have enough room to put a stacking washer and dryer and a shower stall in there"* | The plan scaled against walls measured in the scan (about 18 px to the metre; a doorway on it comes out at a standard 36"), the fixtures drawn to size, and a verdict that names the dimension that decides it. |
| Two boxes drawn on it: *"steal a bit of space from the adjacent closet?"* | A full-size 27" stack in a slice of the janitor closet and a custom 30" shower. Plus a note that the new door must be 32" wide, or the machine won't get in. |

The realtor saw the result before we did anything else with it. That's why this repo exists.

## Then hand it on

The same scene exports the two files the next people in the chain actually ask for:

- **`plan.dxf`** for the architect: a layered drawing (A-WALL, A-WALL-NEW, A-WALL-DEMO, A-GLAZ, A-DOOR, A-FURN…) at true scale. It opens in AutoCAD, BricsCAD, LibreCAD, DraftSight, Revit or SketchUp. It's an underlay to draw over, not a construction set.
- **`takeoff.md` / `.csv`** for the contractor's quote. It lists:
  - room areas, paintable wall and flooring;
  - new wall length, with drywall sheets, studs and track;
  - walls to remove;
  - doors by width;
  - ceiling tiles, full and cut;
  - pot lights.

  Every measured quantity carries its error bar.

From [the example's takeoff](examples/office-wing/out/takeoff.md):

| Item | Quantity | ± |
|---|---:|---:|
| Office | 30.08 m² (324 sq ft) | ±1.18 m² |
| New walls to build | 10.96 m | ±0.70 m |
| New walls: 4×8 drywall sheets (+10%) | 21 sheets | |
| Walls to remove | 4.31 m | ±0.30 m |
| Ceiling tiles to order (+10%) | 343 tiles | |
| Whole wing | 84.14 m² (906 sq ft) | ±1.91 m² |

## Accuracy (read this)

A phone scan is good to **about ±0.1 m**, and it drifts over distance, so every dimension is taken locally, wall to wall, never added up across the floor. A leasing plan scaled against the scan is no better. Every drawing and every fit answer from this tool says so. **Tape-measure anything that has to fit before you buy or build.** This is a planning tool, not a survey and not a building-code review.

## How to use it

Install the plugin (above), then give Claude your scan and talk to it the way you'd talk to a designer. The `fitout` skill carries the method, with the error bar at every step: ingest, measure, place, take markups, render 3D and check fits. See [`skills/fitout/SKILL.md`](skills/fitout/SKILL.md).

1. Scan on a LiDAR iPhone or iPad, with whichever app you like ([choose your scanner](#choose-your-scanner)). Walk slowly and get the corners.
2. Export any format from the table below. Whatever the app gives you free is fine.
3. Drop it into Claude Code with what you want: rooms, seat counts, what must stay.
4. Print or screenshot what comes back, draw on it and send it back. Red means remove the wall, blue means a door. Repeat.
5. Ask for 3D. Ask "will a stacked washer/dryer fit here?"

## Choose your scanner

Use any LiDAR scanning app you like. fitout reads the file itself: you don't convert anything, and you don't need the app's paid tier if its free export is on this list.

| Format | How fitout reads it |
|---|---|
| GLB, glTF, OBJ (+ MTL and textures), PLY, STL | built in (meshes) |
| PLY, LAS, PTS, XYZ, TXT, CSV, ASC, PCD | built in (point clouds) |
| LAZ | `python3 -m pip install "laspy[lazrs]"` |
| E57 | `python3 -m pip install pye57` |
| USDZ, USD, FBX, DAE, 3DS, ABC, .blend, Draco-compressed GLB | converted automatically by [Blender](https://www.blender.org) (free) if it's installed; on a Mac, USDZ also converts through Apple's built-in Model I/O |

**Up axis and units.** fitout takes them from the format where the format defines them: glTF is Y-up, LAS and E57 are Z-up. Otherwise it detects them, and it catches millimetre exports automatically. `ingest.py` prints what it decided and warns you when the ceiling height looks wrong. You can override it with `--up y|z` or `--units m|cm|mm|in|ft`.

**What the popular iPhone apps export,** as of December 2026. Export menus and price tiers change, so check in the app before you pay:

| App | Exports we know of |
|---|---|
| [Polycam](https://poly.cam) | GLB/glTF on the free tier (what we used); OBJ, FBX, DAE, USDZ, STL and PLY on paid plans; DXF, LAS, PTS and XYZ on Business ([pricing](https://poly.cam/pricing), [formats](https://learn.poly.cam/hc/en-us/articles/27756102599572)) |
| [Scaniverse](https://scaniverse.com) | free; OBJ, FBX, GLB, USDZ, STL and PLY meshes or point clouds ([App Store](https://apps.apple.com/us/app/scaniverse-lidar-3d-scanner/id1541433223), [forum](https://community.scaniverse.com/t/which-formats-can-scaniverse-export-to/50)) |
| [3d Scanner App](https://apps.apple.com/us/app/-/id1419913995) | USDZ, OBJ, glTF/GLB, DAE, STL, PLY, PTS, PCD, XYZ, LAS; we haven't checked which are free |

**Phones without LiDAR** work too, through photogrammetry apps, but their scale is less reliable. Tape one wall and compare it with the plan.

**For a scan that measures well:**
- Walk slowly, with the phone at chest height and facing the walls.
- Get every corner.
- Open the doors between rooms.
- Scan the whole floor in one session. Separate scans don't share coordinates.

## Share a slice, not your floor

A whole-floor plan says a lot about a business: where the entrance is, which room holds what, how people move. Our own example shows one wing. Before you post yours, or send it to anyone who doesn't need the lot, cut a slice:

```
python3 tools/redact.py scene.json wing.json --box 0 0 12 7.3 --rename "OFFICE=ROOM" --title "Office wing"
```

`redact.py` makes these cuts:
- It clips every wall, floor and ceiling zone to the box.
- It drops furniture, doors and labels outside the box, and cuts glass and LED runs at its edge.
- It renames the rooms you name, and the word in camera names too.
- It drops eye-level cameras outside the box and re-aims the overview at the slice.
- It closes the cut with a plain wall, so the slice reads as a space, not a section.

Afterwards it checks that no coordinate is left outside the box. Read the result before you share it: a subtitle or a note can still say more than you meant. The scan itself is a separate problem: crop it in your scanner app, or share only the drawings.

## Run the tools yourself

You need Python 3 with numpy and Pillow, and Node 22+. The three.js viewer ships prebuilt in `viewer/dist/`.

```
python3 -m pip install -r requirements.txt
npm run example
```

`npm run example` rebuilds everything in `examples/office-wing/out/` from `src/scene.json`: the walkthrough, plan, DXF and takeoff, plus the fit sketch.

`npm test` covers five things:
- It re-exports the example scan in eleven formats (thirteen with `laspy` and `pye57` installed for LAZ and E57), reads each one back, and checks the floor, ceiling, wall angle and footprint against the original.
- It checks the DXF and takeoff against hand-worked answers.
- It runs the awkward rooms and broken inputs real people send.
- It checks that a redacted slice keeps nothing from outside it.
- It builds a walkthrough from a hostile `scene.json` and checks the page runs none of it and inlines only images.

To render PNG stills, run `npm run example -- --stills` (needs `npm install` for puppeteer, and Chrome). To change the viewer itself, run `npm install && npm run build:viewer`.

## How it works

```
any scan ──ingest.py──▶ topdown / slice / overlay PNGs + scan.json (px → metres)
                         │
                Claude traces walls, places rooms, reads your markups
                         ▼
                    scene.json ──plan_svg.py──▶ 2D plan (SVG / HTML)
                         │
                         ├──viewer/build.mjs──▶ walkthrough.html (three.js, one file)
                         ├──plan_dxf.py──▶ plan.dxf for CAD (AIA layers, true scale)
                         ├──takeoff.py──▶ quantities with ± error bars (Markdown / CSV)
                         └──redact.py──▶ a shareable slice (nothing outside the box)
spec.json ──fit_sketch.py──▶ will-it-fit sketch (PNG)
```

| Path | What it is |
|---|---|
| `tools/ingest.py` | any scan → squared-up top-down, wall slice and pixel-to-metre mapping |
| `tools/scanio.py` | the format readers: meshes, point clouds, up-axis and unit detection, Blender / Model I/O conversion |
| `tools/plan_svg.py` | `scene.json` → dimensioned 2D plan |
| `tools/plan_dxf.py` | `scene.json` → layered DXF (R12) that any CAD program opens; mm, m, in or ft |
| `tools/takeoff.py` | `scene.json` → quantity takeoff: areas, paint, flooring, drywall, studs, doors, ceiling tiles, each with ± |
| `tools/redact.py` | `scene.json` → a slice of it that's safe to share |
| `tools/fit_sketch.py` | JSON spec → scaled fit sketch with clearances and the accuracy line |
| `viewer/` | three.js walkthrough: named camera views, ceiling and lighting, stills |
| `schema/scene.md` | the scene format |
| `catalog/fixtures.json` | typical appliance and furniture sizes (check the spec sheet) |
| `skills/fitout/SKILL.md` | the method Claude follows |
| `examples/office-wing/` | the real run, one wing of it: scan, sketch, prompts, plans, 3D, fit checks |
| `tests/` | format round-trips, exports, awkward rooms, redaction, the viewer |
| `media/reel/` | the demo reel above, rendered from the example by a script (no video editor); the narration is AI-generated |

## Help

Questions and show-and-tell go in [Discussions](https://github.com/XA-Security/fitout/discussions). Bugs go in [Issues](https://github.com/XA-Security/fitout/issues): name your scanner app and export format. Report security problems privately ([how](SECURITY.md)). It's free and kept up on a best-effort basis; [CONTRIBUTING.md](CONTRIBUTING.md) says how to help.

## Credits

Made by [XA Security](https://xasecurity.ca) in Calgary with Claude Code. Scanned with the free Polycam app. 3D by [three.js](https://threejs.org). MIT licence.

The MIT licence covers the code. The XA logo in the example and on the reel's closing card is a trademark of XA Security; please don't reuse it.
