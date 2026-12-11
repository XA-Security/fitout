// Render the demo reel to video. Serves the repo over http (so reel.html can drive the walkthrough iframe),
// steps seek() frame by frame in headless Chrome, and pipes JPEG frames into ffmpeg.
//
//   node media/reel/render.cjs                      -> media/fitout-reel-silent.mp4
//   CUT=short node media/reel/render.cjs            -> media/fitout-reel-short-silent.mp4 (the ~93 s cut)
//   CUT=reel FORMAT=vertical node media/reel/render.cjs  -> media/fitout-reel-reel-vertical-silent.mp4 (~80 s, 1080x1920, Instagram Reels)
//   CUT=short FORMAT=feed45 node media/reel/render.cjs   -> media/fitout-reel-short-feed45-silent.mp4 (1080x1350, LinkedIn feed)
//   node media/reel/render.cjs --at 2,10,45 <dir>   -> PNG stills at those seconds, for checking
//   REPO=github.com/XA-Security/fitout node media/reel/render.cjs   puts the repo URL on the closing card
//
// It also writes media/reel/out/schedule<suffix>.json, the suffix being -<CUT>-<FORMAT> for whichever are set. Then: python3 media/reel/music.py, python3 media/reel/mix.py (see media/reel/README.md).
const puppeteer = require('puppeteer');
const http = require('http');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

const ROOT = path.resolve(__dirname, '../..');
const FPS = 30;
const args = process.argv.slice(2);
const at = args[0] === '--at' ? args[1].split(',').map(Number) : null;
const CUT = process.env.CUT || '', FORMAT = process.env.FORMAT || '';
const SIZES = { '': [1920, 1080], vertical: [1080, 1920], feed45: [1080, 1350] };
if (!SIZES[FORMAT]) throw new Error('FORMAT is vertical, feed45 or unset (1920x1080)');
const [VW, VH] = SIZES[FORMAT];
const SFX = (CUT ? '-' + CUT : '') + (FORMAT ? '-' + FORMAT : '');
const out = at ? path.resolve(args[2] || 'reel-stills') : path.resolve(args[0] || path.join(ROOT, `media/fitout-reel${SFX}-silent.mp4`));
const MAC = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const CHROME = process.env.CHROME || (fs.existsSync(MAC) ? MAC : undefined);
const GPU = ['--enable-gpu', '--ignore-gpu-blocklist', ...(process.platform === 'darwin' ? ['--use-angle=metal'] : [])];
const SW = ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'];
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp', '.css': 'text/css', '.svg': 'image/svg+xml' };

function serve() {
  const srv = http.createServer((req, res) => {
    const p = path.normalize(path.join(ROOT, decodeURIComponent(req.url.split(/[?#]/)[0])));
    if (p !== ROOT && !p.startsWith(ROOT + path.sep)) { res.writeHead(403).end(); return; }

    fs.readFile(p, (err, buf) => {
      if (err) { res.writeHead(404).end(); return; }
      res.writeHead(200, { 'content-type': MIME[path.extname(p)] || 'application/octet-stream' }).end(buf);
    });
  });
  return new Promise((r) => srv.listen(0, '127.0.0.1', () => r(srv)));
}

async function open(flags, url) {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: [...flags, '--no-first-run', '--hide-scrollbars', '--disable-background-timer-throttling', '--disable-renderer-backgrounding'] });
  const page = await browser.newPage();
  const errs = [];
  page.on('console', (m) => { if (['error', 'warning'].includes(m.type())) errs.push(`${m.type()}: ${m.text()}`); });
  page.on('pageerror', (e) => errs.push('pageerror: ' + e.message));
  await page.setViewport({ width: VW, height: VH, deviceScaleFactor: 1 });
  await page.goto(url, { waitUntil: 'load', timeout: 120000 });
  await page.waitForFunction('window.__reelReady === true', { timeout: 240000 });
  const gl = await page.evaluate(() => {
    const c = document.createElement('canvas').getContext('webgl2');
    const ext = c && c.getExtension('WEBGL_debug_renderer_info');
    return ext ? c.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'unknown';
  });
  return { browser, page, errs, gl };
}

(async () => {
  const srv = await serve();
  const qs = [process.env.REPO && `repo=${encodeURIComponent(process.env.REPO)}`, CUT && `cut=${CUT}`, FORMAT && `fmt=${FORMAT}`].filter(Boolean).join('&');
  const url = `http://127.0.0.1:${srv.address().port}/media/reel/reel.html` + (qs ? '?' + qs : '');
  let s;
  try { s = await open(GPU, url); if (/swiftshader/i.test(s.gl)) throw new Error('software GL'); }
  catch (e) { if (s) await s.browser.close(); console.log('GPU path unavailable (' + e.message + '), using SwiftShader'); s = await open(SW, url); }
  const { browser, page, errs, gl } = s;
  const dur = await page.evaluate(() => window.REEL_DURATION);
  console.log('renderer:', gl, '| duration', dur.toFixed(2), 's');
  // when each narration line starts, where the music changes section, and the beats: for music.py and mix.py
  const sched = await page.evaluate(() => ({ duration: window.REEL_DURATION, vo: window.VO_SCHEDULE, cues: window.REEL_CUES, beats: window.REEL_BEATS }));
  fs.mkdirSync(path.join(ROOT, 'media/reel/out'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, `media/reel/out/schedule${SFX}.json`), JSON.stringify(sched, null, 1));
  console.log('beats:', sched.beats.map((b) => `${b.id}@${b.start.toFixed(1)}+${b.d.toFixed(1)}`).join(' '));

  if (at) {
    fs.mkdirSync(out, { recursive: true });
    for (const t of at) {
      await page.evaluate((t) => window.seek(t), t);
      const f = path.join(out, `t${String(t).padStart(5, '0')}.png`);
      await page.screenshot({ path: f });
      console.log(t, '->', f);
    }
  } else {
    const n = Math.round(dur * FPS);
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg', '-i', '-',
      '-vf', 'scale=in_range=full:in_color_matrix=bt601:out_range=tv:out_color_matrix=bt709,format=yuv420p',
      // JPEG frames are full-range BT.601; players and uploads expect limited-range BT.709, tagged as such
      '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
      '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((r, j) => ff.on('close', (c) => (c ? j(new Error('ffmpeg exit ' + c)) : r())));
    const t0 = Date.now();
    for (let i = 0; i < n; i++) {
      await page.evaluate((t) => window.seek(t), i / FPS);
      const buf = await page.screenshot({ type: 'jpeg', quality: 93, optimizeForSpeed: true });
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
      if (i % 150 === 0) console.log(`frame ${i}/${n}  ${((Date.now() - t0) / 1000).toFixed(0)}s`);
    }
    ff.stdin.end();
    await done;
    console.log('wrote', out, `${n} frames in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  if (errs.length) console.log('console:\n' + [...new Set(errs)].slice(0, 30).join('\n'));
  await browser.close();
  srv.close();
})().catch((e) => { console.error(e); process.exit(1); });
