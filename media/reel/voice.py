"""Voice the reel's narration with ElevenLabs. Standard library only.

    ELEVENLABS_API_KEY=... python3 media/reel/voice.py [--force] [key ...]

Reads media/reel/narration.json and writes media/reel/out/vo/<key>.mp3 for every line (or just the keys given).
Lines already on disk are skipped unless --force. The voice is AI-generated: say so wherever the reel is shown.
If you change a line, re-measure it and update VO_END and SUBS in reel.html, or the subtitles drift.
"""
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out", "vo")
args = sys.argv[1:]
force = "--force" in args
keys = [a for a in args if not a.startswith("--")]

key = os.environ.get("ELEVENLABS_API_KEY")
if not key:
    sys.exit("set ELEVENLABS_API_KEY")
cfg = json.load(open(os.path.join(HERE, "narration.json")))
lines = cfg["lines"]
unknown = [k for k in keys if k not in lines]
if unknown:
    sys.exit("no such line: " + ", ".join(unknown))
os.makedirs(OUT, exist_ok=True)
url = f"https://api.elevenlabs.io/v1/text-to-speech/{cfg['voice_id']}?output_format=mp3_44100_128"

for k in keys or list(lines):
    dst = os.path.join(OUT, k + ".mp3")
    if os.path.exists(dst) and not force:
        print("have", k)
        continue
    body = json.dumps({"text": lines[k], "model_id": cfg["model_id"], "voice_settings": cfg["voice_settings"]}).encode()
    req = urllib.request.Request(url, data=body, headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            audio = r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"{k}: HTTP {e.code} {e.read()[:200]!r}")
    with open(dst + ".part", "wb") as f:
        f.write(audio)
    os.replace(dst + ".part", dst)
    print("voiced", k, len(audio) // 1024, "KB")
