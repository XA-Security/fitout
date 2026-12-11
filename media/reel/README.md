# The demo reel

`reel.html` is the whole video: a 1920×1080 page where every frame is a pure function of time (`window.seek(t)`).
It drives the real `walkthrough.html` from `examples/office-floor/` in an iframe, through the viewer's `setCam` API,
and lays the process images and the real prompts from `examples/office-floor/process/prompts.md` over it.
No video editor, no stock footage, and no downloaded music.

Requires Node 22+, `puppeteer` (an optional dependency: `npm install`), `ffmpeg`, and Python 3 with numpy.
The narration is AI-generated (ElevenLabs); everything it describes, and every prompt on screen, is real.

There are two cuts from the same page: the full walkthrough (about three minutes, all ten prompts) and a short
cut (`?cut=short`, about a minute and a half, six of them) that skips the typing and keeps the highlights.

```bash
# 1. narration: one MP3 per line of narration.json, in media/reel/out/vo/ (skips lines already there)
ELEVENLABS_API_KEY=... python3 media/reel/voice.py

# 2. pictures: about 5,300 frames for the full cut; a few minutes on a GPU
REPO=github.com/XA-Security/fitout node media/reel/render.cjs             # media/fitout-reel-silent.mp4
REPO=github.com/XA-Security/fitout CUT=short node media/reel/render.cjs   # media/fitout-reel-short-silent.mp4

# 3. music: an original bed synthesised with numpy, cut to the reel's beats from the schedule step 2 wrote
python3 media/reel/music.py media/reel/out/music.wav media/reel/out/schedule.json
python3 media/reel/music.py media/reel/out/music-short.wav media/reel/out/schedule-short.json

# 4. mix: voice over music (ducked), normalised to -16 LUFS, muxed onto the pictures
python3 media/reel/mix.py             # media/fitout-reel.mp4
python3 media/reel/mix.py --short     # media/fitout-reel-short.mp4

# 5. the README GIF, from the short cut: scan to plan, the pen markup, red and blue, the 3D with its takeoff
#    (holds the last frame 1.5 s). About 21 s, 720 px, 10 fps, under 5 MB. The trims are seconds into the
#    short cut: re-pick them from stills if you change its timing.
ffmpeg -i media/fitout-reel-short-silent.mp4 -filter_complex \
  "[0:v]trim=9.4:15.2,setpts=PTS-STARTPTS[a];[0:v]trim=18.2:21.4,setpts=PTS-STARTPTS[b];\
   [0:v]trim=24.6:28.4,setpts=PTS-STARTPTS[c];[0:v]trim=33.0:39.4,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=1.5[d];\
   [a][b][c][d]concat=n=4:v=1,fps=10,scale=720:-1:flags=lanczos,split[x][y];[x]palettegen=max_colors=64:stats_mode=diff[p];[y][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" \
  media/fitout-reel.gif
```

The subtitles and the timing come from the takes themselves: `VO_END` and `SUBS` in `reel.html` hold where each line
ends and where each phrase starts, measured on the recordings. Change a line in `narration.json` and you re-voice it
(`voice.py --force <key>`), then re-measure it, or the subtitles drift. The page warns in the console if a line
runs past the end of its scene. The `3d` take in the published reel was edited down from a longer recording to
the line now in `narration.json`; `voice.py --force 3d` records it fresh.

Two portrait versions for social, laid out for phones (subtitles and text clear of each platform's buttons):

```sh
# Instagram Reel, 9:16 at 1080x1920: the short cut minus the pen-markup and red-blue beats, 79 s
REPO=github.com/XA-Security/fitout CUT=reel FORMAT=vertical node media/reel/render.cjs
python3 media/reel/music.py media/reel/out/music-reel-vertical.wav media/reel/out/schedule-reel-vertical.json
python3 media/reel/mix.py --sfx -reel-vertical      # media/fitout-reel-reel-vertical.mp4

# LinkedIn feed, 4:5 at 1080x1350: the short cut, 93 s
REPO=github.com/XA-Security/fitout CUT=short FORMAT=feed45 node media/reel/render.cjs
python3 media/reel/music.py media/reel/out/music-short-feed45.wav media/reel/out/schedule-short-feed45.json
python3 media/reel/mix.py --sfx -short-feed45       # media/fitout-reel-short-feed45.mp4
```

`FORMAT` sets the page size and the layout; `CUT=reel` is a shorter cut, and the portrait layouts only cover
`CUT=short` and `CUT=reel` (the page warns otherwise). The page takes the same as `&cut=reel&fmt=vertical`.

To check a few frames without rendering the lot: `node media/reel/render.cjs --at 2,10,45 /tmp/reel-stills`.
To watch it in real time, serve the repo root and open `media/reel/reel.html?play` (add `&cut=short` for the short cut).
