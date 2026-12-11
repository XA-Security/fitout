// Viewer build test: a scene.json is data from wherever it came from, so the HTML it builds must not
// run anything the scene says, and the build must refuse to inline files that aren't images.
//   node tests/test_viewer.mjs        (a second; no dependencies)
import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, copyFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const BUILD = join(ROOT, 'viewer/build.mjs');
const tmp = mkdtempSync(join(tmpdir(), 'fitout-viewer-'));
const fails = [];
const check = (ok, what) => { console.log((ok ? '  ok    ' : '  FAIL  ') + what); if (!ok) fails.push(what); };

const base = {
  meta: { H: 2.7, T: 0.5, title: '<img src=x onerror=alert(1)>', caption: '"><script>alert(2)</script>',
          note: '<b>Tape first.</b><script>alert(3)</script><i onclick="x">i</i>', brand: { accent: 'red;}</style><script>alert(4)</script>' } },
  floors: [{ p: [[0, 0], [5, 0], [5, 4], [0, 4]] }],
  labels: [{ x: 1, y: 1, t: '</script><script>alert(5)</script>', s: '<b>x</b>' }],
  prisms: [],
};
const build = (scene, name) => {
  const f = join(tmp, name + '.json'), out = join(tmp, name + '.html');
  writeFileSync(f, JSON.stringify(scene));
  try { execFileSync('node', [BUILD, f, out], { stdio: 'pipe', cwd: tmp }); return { ok: true, html: readFileSync(out, 'utf8') }; }
  catch (e) { return { ok: false, err: String(e.stderr) }; }
};

console.log('escaping');
const r = build(base, 'hostile');
check(r.ok, 'builds a hostile scene');
if (r.ok) {
  const h = r.html;
  for (let i = 1; i <= 5; i++) check(!h.includes(`<script>alert(${i})`), `payload ${i} does not run`);
  check(!h.includes('<img src=x'), 'title is text');
  check(h.includes('<b>Tape first.</b>'), 'note keeps <b>');
  check(!/<i onclick/.test(h), 'note drops attributes');
  check(h.includes('stroke="#FFEE00"'), 'bad accent falls back to the default colour');
}

console.log('brand images');
writeFileSync(join(tmp, 'fake.png'), 'not really a png');
copyFileSync(join(ROOT, 'examples/office-floor/brand/xa-mark-white.png'), join(tmp, 'mark.png'));
const brand = (v) => build({ ...base, meta: { ...base.meta, brand: { mark: v } } }, 'brand');
check(!brand('fake.png').ok, 'refuses a .png that is not a PNG');
check(!brand('../../../../../../etc/passwd').ok, 'refuses a file that is not an image');
check(!brand('data:text/html;base64,PHNjcmlwdD4=').ok, 'refuses a non-image data URI');
check(!brand('missing.png').ok, 'refuses a missing file, with a message');
const good = brand('mark.png');
check(good.ok && good.html.includes('src="data:image/png;base64,'), 'inlines a real PNG');
const elsewhere = mkdtempSync(join(tmpdir(), 'fitout-elsewhere-'));
copyFileSync(join(tmp, 'mark.png'), join(elsewhere, 'mark.png'));
check(!brand(join(elsewhere, 'mark.png')).ok, 'refuses a real PNG outside the scene folder and the current folder');
rmSync(elsewhere, { recursive: true, force: true });

console.log('sparse scenes');
const sparse = build({ floors: [{ p: [[0, 0], [3, 0], [3, 2], [0, 2]], r: 0.8 }],
                       doors: [{ h: [1, 0], o: [1.9, 0], sw: [0, 1] }] }, 'sparse');
check(sparse.ok, `builds with no meta, no views, a bare door and a numeric floor r (${sparse.ok ? 'ok' : sparse.err.slice(-120)})`);


rmSync(tmp, { recursive: true, force: true });
console.log('\n' + (fails.length ? `${fails.length} FAILED` : 'ALL PASSED'));
process.exit(fails.length ? 1 : 0);
