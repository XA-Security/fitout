"""Lay the narration over the music and the pictures. Needs ffmpeg.

    python3 media/reel/mix.py            # full cut:  media/fitout-reel.mp4
    python3 media/reel/mix.py --short    # short cut: media/fitout-reel-short.mp4
    python3 media/reel/mix.py --sfx -reel-vertical   # any other render: the suffix render.cjs used

Each line starts where reel.html scheduled it (schedule.json, written by render.cjs). The music ducks under the
voice with a sidechain compressor, and the result is normalised to -16 LUFS for the web.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "out")
short = "--short" in sys.argv
sfx = "-short" if short else ""
if "--sfx" in sys.argv:
    sfx = sys.argv[sys.argv.index("--sfx") + 1]
sched_path = os.path.join(OUT, f"schedule{sfx}.json")
music = os.path.join(OUT, f"music{sfx}.wav")
silent = os.path.join(ROOT, "media", f"fitout-reel{sfx}-silent.mp4")
dst = os.path.join(ROOT, "media", f"fitout-reel{sfx}.mp4")
for p in (sched_path, music, silent):
    if not os.path.exists(p):
        sys.exit(f"missing {os.path.relpath(p, ROOT)}: render the pictures, then run music.py (see media/reel/README.md)")

sched = json.load(open(sched_path))
vo, total = sched["vo"], sched["duration"]
cmd = ["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", music]
chain, labels = [], []
for i, (key, start) in enumerate(vo):
    stem = os.path.join(OUT, "vo", key + ".mp3")
    if not os.path.exists(stem):
        sys.exit(f"missing {os.path.relpath(stem, ROOT)}: run voice.py")
    cmd += ["-i", stem]
    ms = max(0, round(start * 1000))
    chain.append(f"[{i + 2}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{i}]")
    labels.append(f"[v{i}]")
# Pad the voice bus to the full running time: the ducker stops when its key input ends, which would
# otherwise clip the music tail and, through -shortest, the last seconds of the close card.
chain.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total:.3f},asplit=2[vo][key]")
chain.append("[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.55[mus]")
chain.append("[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]")
chain.append("[duck][vo]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
cmd += ["-filter_complex", ";".join(chain), "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", dst]
subprocess.run(cmd, check=True)
print("wrote", os.path.relpath(dst, ROOT))
