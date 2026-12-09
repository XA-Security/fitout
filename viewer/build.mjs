// Build one offline HTML walkthrough from a scene.json. No dependencies beyond Node.
// usage: node viewer/build.mjs <scene.json> <out.html>
// meta.brand image paths (decal, screen, mark) resolve relative to scene.json and are inlined as data URIs.
// Only real PNG / JPEG / WebP / SVG files under 8 MB, inside the scene's folder or the folder you run this from, are
// inlined, so a downloaded scene can't pull an arbitrary file from elsewhere on your disk into a page you then send.
import { readFileSync, writeFileSync, mkdirSync, existsSync, statSync, realpathSync } from 'node:fs';
import { dirname, join, resolve, extname, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = dirname(fileURLToPath(import.meta.url));
const [sceneArg, outArg] = process.argv.slice(2);
if (!sceneArg || !outArg) { console.error('usage: node viewer/build.mjs <scene.json> <out.html>'); process.exit(1); }
const bundle = join(here, 'dist', 'viewer.min.js');
if (!existsSync(bundle)) { console.error('viewer/dist/viewer.min.js missing: run npm run build:viewer'); process.exit(1); }
const S = JSON.parse(readFileSync(sceneArg, 'utf8'));
const M = S.meta ||= {}, B = M.brand ||= {}, base = dirname(resolve(sceneArg));
const MIME = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.svg': 'image/svg+xml', '.webp': 'image/webp' };
const die = (m) => { console.error('build.mjs: ' + m); process.exit(1); };
const isImage = (b, mime) => mime === 'image/png' ? b.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
  : mime === 'image/jpeg' ? b[0] === 0xff && b[1] === 0xd8
  : mime === 'image/webp' ? b.subarray(0, 4).toString() === 'RIFF' && b.subarray(8, 12).toString() === 'WEBP'
  : /<svg[\s>]/i.test(b.subarray(0, 4096).toString('utf8'));
for (const k of ['decal', 'screen', 'mark']) {
  if (B[k] == null) continue;
  if (typeof B[k] !== 'string') die(`meta.brand.${k} must be a file path`);
  if (B[k].startsWith('data:')) { if (!/^data:image\/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$/.test(B[k])) die(`meta.brand.${k}: only base64 PNG, JPEG, WebP or SVG data URIs`); continue; }
  const f = resolve(base, B[k]), mime = MIME[extname(f).toLowerCase()];
  if (!mime) die(`meta.brand.${k}: ${B[k]} is not a .png, .jpg, .webp or .svg`);
  if (!existsSync(f) || !statSync(f).isFile()) die(`meta.brand.${k}: ${B[k]} not found (paths are relative to the scene.json)`);
  const real = realpathSync(f), within = (root) => real.startsWith(realpathSync(root) + sep);
  if (!within(base) && !within(process.cwd())) die(`meta.brand.${k}: ${B[k]} is outside the scene's folder and the current folder; copy it next to the scene.json`);

  if (statSync(f).size > 8 << 20) die(`meta.brand.${k}: ${B[k]} is over 8 MB`);
  const buf = readFileSync(f);
  if (!isImage(buf, mime)) die(`meta.brand.${k}: ${B[k]} is not a real ${extname(f)} image`);
  B[k] = `data:${mime};base64,` + buf.toString('base64');
}
const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
// the note may use <b>, <i> and <br>; everything else is shown as text
const rich = (t) => esc(t).replace(/&lt;(\/?)(b|i|br)\s*\/?&gt;/gi, (_, s, tag) => `<${s}${tag.toLowerCase()}>`);
const colour = (c, d) => /^#[0-9a-f]{3,8}$/i.test(String(c)) ? c : d;
const title = M.title || 'Floor plan · 3D';
const fill = {
  '{{TITLE}}': esc(title),
  '{{NOTE}}': M.note ? rich(M.note) : '<b>Indicative only.</b> Built from a phone scan, about ±0.1 m. Tape-measure every critical dimension before you buy or build.',
  '{{CAPTION}}': esc(M.caption || title),
  '{{MARK}}': B.mark ? `<img src="${B.mark}" alt="">` : '',
  '{{ACCENT}}': colour(B.accent, '#FFEE00'),
};
let html = readFileSync(join(here, 'template.html'), 'utf8');
for (const [k, v] of Object.entries(fill)) html = html.split(k).join(v);
const js = readFileSync(bundle, 'utf8').replace(/<\/script/gi, '<\\/script');
const scene = JSON.stringify(S).replace(/</g, '\\u003c');
for (const m of ['/*SCENE*/', '<script>/*BUNDLE*/</script>']) if (html.split(m).length !== 2) throw new Error(`marker ${m} must appear once`);
html = html.replace('/*SCENE*/', () => scene).replace('<script>/*BUNDLE*/</script>', () => '<script>' + js + '</script>');
mkdirSync(dirname(resolve(outArg)), { recursive: true });
writeFileSync(outArg, html);
console.log('wrote', outArg, (html.length / 1024) | 0, 'KB');
