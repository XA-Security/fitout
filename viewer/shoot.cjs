// Render stills from a built walkthrough. usage: node viewer/shoot.cjs <html> <outdir> [view,view|all] [tuneJSON]
// Uses system Chrome if present (or $CHROME), else puppeteer's own. Tries the GPU first, falls back to SwiftShader.
let puppeteer;
try { puppeteer = require(require.resolve('puppeteer', { paths: [process.cwd(), __dirname, require('path').join(__dirname, '..')] })); }
catch { console.error('shoot.cjs needs puppeteer for the stills. Run "npm install puppeteer" in this folder (or in the plugin folder), then try again.\nThe walkthrough HTML itself does not need it.'); process.exit(1); }
const path = require('path');
const fs = require('fs');
const [html, outDir, viewsArg, tuneArg] = process.argv.slice(2);
const MAC = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const CHROME = process.env.CHROME || (fs.existsSync(MAC) ? MAC : undefined);
const GPU = ['--enable-gpu', '--ignore-gpu-blocklist', ...(process.platform === 'darwin' ? ['--use-angle=metal'] : [])];

const SW = ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'];
const W = +(process.env.SHOT_W || 1600), H = +(process.env.SHOT_H || 1000);

async function open(flags) {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: [...flags, '--no-first-run', '--hide-scrollbars'] });
  const page = await browser.newPage();
  const errs = [];
  page.on('console', m => { if (['error', 'warning'].includes(m.type())) errs.push(`${m.type()}: ${m.text()}`); });
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  await page.setViewport({ width: W, height: H, deviceScaleFactor: 2 });
  await page.goto('file://' + path.resolve(html), { waitUntil: 'load', timeout: 120000 });
  await page.waitForFunction('window.__ready === true', { timeout: 180000 });
  const gl = await page.evaluate(() => {
    const c = document.createElement('canvas').getContext('webgl2');
    const ext = c && c.getExtension('WEBGL_debug_renderer_info');
    return ext ? c.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'unknown';
  });
  return { browser, page, errs, gl };
}

(async () => {
  let s;
  try { s = await open(GPU); if (/swiftshader/i.test(s.gl)) throw new Error('software GL'); }
  catch (e) { if (s) await s.browser.close(); console.log('GPU path unavailable (' + e.message + '), using SwiftShader'); s = await open(SW); }
  const { browser, page, errs, gl } = s;
  console.log('renderer:', gl);
  const all = await page.evaluate(() => Object.keys(window.SCENE.views));
  const views = viewsArg && viewsArg !== 'all' ? viewsArg.split(',') : all;
  if (tuneArg) await page.evaluate(t => window.retune(t), JSON.parse(tuneArg));
  fs.mkdirSync(outDir, { recursive: true });
  for (const v of views) {
    const t0 = Date.now();
    await page.evaluate(v => { window.setShot(true); window.setView(v); window.renderNow(); }, v);
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
    await page.evaluate(() => window.renderNow());
    const f = path.join(outDir, `${v}.png`);
    await page.screenshot({ path: f });
    console.log(v, '->', f, Date.now() - t0, 'ms');
  }
  if (errs.length) console.log('console:\n' + [...new Set(errs)].slice(0, 30).join('\n'));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
