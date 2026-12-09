#!/bin/sh
# Rebuild the worked example from src/scene.json: 3D walkthrough, 2D plan, DXF, quantity takeoff, fit check, stills.
set -e
cd "$(dirname "$0")"
mkdir -p out
node ../../viewer/build.mjs src/scene.json out/walkthrough.html
python3 ../../tools/plan_svg.py src/scene.json out/plan.svg --html out/plan.html
python3 ../../tools/plan_dxf.py src/scene.json out/plan.dxf
python3 ../../tools/takeoff.py src/scene.json --md out/takeoff.md --csv out/takeoff.csv
python3 ../../tools/fit_sketch.py fit/janitor-closet.json fit/janitor-closet.png
if [ "$1" = "--stills" ]; then mkdir -p stills && node ../../viewer/shoot.cjs out/walkthrough.html stills all; fi
echo done
