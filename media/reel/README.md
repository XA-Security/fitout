# The demo reel

`reel.html` is the whole video: a 1920×1080 page where every frame is a pure function of time (`window.seek(t)`).
It drives the real `walkthrough.html` from `examples/office-wing/` in an iframe, through the viewer's `setCam` API,
and lays the process images and the real prompts from `examples/office-wing/process/prompts.md` over it.
No video editor, no stock footage, and no downloaded music.

Requires Node 22+, `puppeteer` (an optional dependency: `npm install`), `ffmpeg`, and Python 3 with numpy.

```bash
# 1. pictures (about 3,000 frames; a few minutes on a GPU)
node media/reel/render.cjs                      # media/fitout-reel-silent.mp4
REPO=github.com/XA-Security/fitout node media/reel/render.cjs   # same, with the repo URL on the closing card

# 2. music: an original bed synthesised with numpy, cut to the reel's beats
python3 media/reel/music.py                     # media/reel/out/music.wav

# 3. mux
ffmpeg -i media/fitout-reel-silent.mp4 -i media/reel/out/music.wav \
  -c:v copy -c:a aac -b:a 192k -shortest -movflags +faststart media/fitout-reel.mp4

# 4. the README GIF: three highlights, 720 px, 10 fps, under 8 MB
ffmpeg -i media/fitout-reel-silent.mp4 -filter_complex \
  "[0:v]trim=18.2:32.6,setpts=PTS-STARTPTS[a];[0:v]trim=39.2:55,setpts=PTS-STARTPTS[b];[0:v]trim=84:93.6,setpts=PTS-STARTPTS[c];\
   [a][b][c]concat=n=3:v=1,fps=10,scale=720:-1:flags=lanczos,split[x][y];[x]palettegen=max_colors=96:stats_mode=diff[p];[y][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" \
  media/fitout-reel.gif
```

To check a few frames without rendering the lot: `node media/reel/render.cjs --at 2,10,45 /tmp/reel-stills`.
To watch it in real time, serve the repo root and open `media/reel/reel.html?play`.
