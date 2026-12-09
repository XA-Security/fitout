// fitout viewer: one offline three.js walkthrough from a scene.json (see schema/scene.md).
// The scene is inlined by build.mjs as window.SCENE; plan x = metres east, plan y = metres south, three = (x, height, y).
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from 'three/examples/jsm/renderers/CSS2DRenderer.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { Reflector } from 'three/examples/jsm/objects/Reflector.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
const S = window.SCENE;
for (const k of ['floors', 'prisms', 'cyl', 'glass', 'doors', 'chairs', 'lounges', 'armchairs', 'bistro', 'desks', 'tables', 'monitors', 'screens', 'labels', 'cylm', 'plants', 'rounds', 'mirrors', 'ceil', 'pots', 'paint']) S[k] ||= [];
S.views ||= {};
const M = S.meta ||= {}, H = M.H ??= 2.6, T = M.T ??= 0.6096; M.DESK_H ??= 0.74;
const BR = M.brand || {};                      // optional: { decal, screen, accent, screenBg } (images arrive as data URIs)
const TUNE = { sun: 2.6, hemi: 0.95, env: 0.3, pot: 8, acc: 11, exposure: 1.0, bloom: 0.35, led: 2.4, ceilGlow: 0.16 };

// ---------- seeded randomness, so every render is identical ----------
let seed = 20261203;
const rnd = () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

// ---------- renderer, scene, camera ----------
const app = document.getElementById('app');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
const COARSE = matchMedia('(pointer: coarse)').matches;
const DPR = Math.min(window.devicePixelRatio || 1, COARSE ? 1.5 : 2);
renderer.setPixelRatio(DPR);
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = THREE.NeutralToneMapping;
renderer.toneMappingExposure = TUNE.exposure;
app.appendChild(renderer.domElement);
const lr = new CSS2DRenderer();
lr.setSize(innerWidth, innerHeight);
lr.domElement.className = 'labels';
app.appendChild(lr.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, innerWidth / innerHeight, 0.05, 500);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = false;
controls.screenSpacePanning = true;

const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = TUNE.env;

// sky: gradient sphere, darker below the horizon
const sky = new THREE.Mesh(new THREE.SphereGeometry(300, 32, 16), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false,
  uniforms: { top: { value: new THREE.Color('#a7bfd2') }, hor: { value: new THREE.Color('#e6eaec') }, bot: { value: new THREE.Color('#8e908d') } },
  vertexShader: 'varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'uniform vec3 top, hor, bot; varying vec3 vP; void main(){ float h = vP.y; vec3 c = h > 0.0 ? mix(hor, top, pow(h, 0.6)) : mix(hor, bot, pow(-h, 0.3)); gl_FragColor = vec4(c, 1.0); }',
}));
sky.renderOrder = -1;
scene.add(sky);

// daylight: low winter-ish sun from the SSW, through the south and west glass
const hemi = new THREE.HemisphereLight(0xe3ecf3, 0xb5aa9b, TUNE.hemi);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xfff0dc, TUNE.sun);
const BB = new THREE.Box2();
for (const f of S.floors) for (const [x, y] of f.p) BB.expandByPoint(new THREE.Vector2(x, y));
for (const p of S.prisms) for (const [x, y] of p.p) BB.expandByPoint(new THREE.Vector2(x, y));
if (BB.isEmpty()) BB.set(new THREE.Vector2(-5, -5), new THREE.Vector2(5, 5));
const bc = BB.getCenter(new THREE.Vector2()), EXT = BB.getSize(new THREE.Vector2()).length() / 2 + 1.5, SDIST = Math.max(60, EXT * 3);
const SD = new THREE.Vector3(...(M.sun || [-0.306, 0.602, 0.738])).normalize();   // direction TO the sun, three axes
const CEN = new THREE.Vector3(bc.x, 0, bc.y);
// a scene with no cameras still opens: one overview from the south-east corner, looking at the middle
if (!Object.keys(S.views).length) {   // no cameras given: frame the whole floor and its walls from a corner, 40° lens
  const h = (S.meta && +S.meta.H) || 2.7, d = Math.hypot(BB.getSize(new THREE.Vector2()).length() / 2, h / 2) * 1.15 / Math.sin(20 * Math.PI / 180) / 1.786;
  S.views.overview = { pos: [bc.x + d, bc.y + d, h * 0.3 + d * 1.1], tgt: [bc.x, bc.y, h * 0.3], fov: 40, name: 'Overview', ceil: false, labels: true };
}

sun.position.copy(CEN).addScaledVector(SD, SDIST);
sun.target.position.copy(CEN);
sun.castShadow = true;
sun.shadow.mapSize.set(COARSE ? 2048 : 4096, COARSE ? 2048 : 4096);
Object.assign(sun.shadow.camera, { left: -EXT, right: EXT, top: EXT, bottom: -EXT, near: SDIST - EXT * 1.6, far: SDIST + EXT * 1.6 });
sun.shadow.bias = -0.0003;
sun.shadow.normalBias = 0.025;
sun.shadow.radius = 2;
scene.add(sun, sun.target);

// ---------- helpers ----------
const keep = ['position', 'normal', 'uv'];
function flat(g) {
  const n = g.index ? g.toNonIndexed() : g;
  for (const k of Object.keys(n.attributes)) if (!keep.includes(k)) n.deleteAttribute(k);
  n.clearGroups();
  return n;
}
const merge = (list) => mergeGeometries(list.map(flat), false);
const shapeOf = (pts) => new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x, -y)));
function prismGeo(p, z0, z1) {
  const g = new THREE.ExtrudeGeometry(shapeOf(p), { depth: Math.max(z1 - z0, 0.001), bevelEnabled: false });
  g.rotateX(-Math.PI / 2); g.translate(0, z0, 0);
  return g;
}
function flatGeo(p, h) {                     // horizontal polygon at height h, uv in plan metres
  const g = new THREE.ShapeGeometry(shapeOf(p));
  g.rotateX(-Math.PI / 2); g.translate(0, h, 0);
  return g;
}
const yawTo = (fx, fy) => Math.atan2(fx, fy);   // local +z faces plan direction (fx, fy)
function placed(g, x, y, yaw, h = 0) {
  g.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(x, h, y), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), yaw), new THREE.Vector3(1, 1, 1)));
  return g;
}
const box = (w, h, d, cx, cy, cz) => new THREE.BoxGeometry(w, h, d).translate(cx, cy, cz);   // local (x, height, z)
function canvasTex(w, h, draw, srgb = true) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = renderer.capabilities.getMaxAnisotropy();
  return t;
}
const loadImg = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });

// ---------- materials ----------
const std = (c, r = 0.85, o = {}) => new THREE.MeshStandardMaterial({ color: c, roughness: r, metalness: 0, ...o });
const WALL = '#efebe4', NEWWALL = '#8fb8ef';
const MAT = {
  wall: std(WALL, 0.9), ext: std(WALL, 0.9), shaft: std(WALL, 0.9), column: std(WALL, 0.9), wallNew: std(WALL, 0.9),
  frame: std('#3c3c3c', 0.45, { metalness: 0.3 }),
  winglass: std('#bcd3dc', 0.05, { transparent: true, opacity: 0.15, depthWrite: false }),
  slab: std('#b9b6b0', 0.95),
  counter: std('#f2f2f0', 0.55), cap: std('#2b2b2b', 0.35), top: std('#cfc6b8', 0.6), millwork: std('#e8e5df', 0.55),
  shelf: std('#d8d4cc', 0.8), copier: std('#e6e6e3', 0.5), copier2: std('#3a3a3a', 0.5), cabinet: std('#6b6b6b', 0.6), dark: std('#2a2a2a', 0.5),
  door: std('#b59a76', 0.6),
  demo: std('#e5484d', 0.8, { transparent: true, opacity: 0.35, depthWrite: false }),
  opt: std(WALL, 0.9, { transparent: true, opacity: 0.45, depthWrite: false }),
  led: new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 0.74, 0.46).multiplyScalar(TUNE.led * 2) }),
  chair: std('#2a2a2c', 0.7), lounge: std('#5b5f63', 0.95), desk: std('#f1efea', 0.5), oak: std('#a8977f', 0.55),
  leg: std('#3a3a3a', 0.45, { metalness: 0.4 }), mon: std('#1d1d1f', 0.35),
  glass: std('#c9dde3', 0.05, { transparent: true, opacity: 0.18, depthWrite: false }),
  frost: std('#f3f5f5', 0.9, { transparent: true, opacity: 0.62, depthWrite: false }),
  fabric: std('#cdbfa9', 0.95), rug: std('#d8d0c2', 1.0), metal: std('#2f3133', 0.4, { metalness: 0.6 }),
  pad: std('#1e1e1f', 0.6), chrome: std('#c8c8c8', 0.25, { metalness: 0.9 }), cooler: std('#f4f4f2', 0.4),
  bottle: std('#9cc7e6', 0.1, { transparent: true, opacity: 0.55, depthWrite: false }), planter: std('#2b2b2c', 0.6),
  leaf: std('#5d8a4e', 0.75, { flatShading: true }), leaf2: std('#44703c', 0.75, { flatShading: true }), soil: std('#3a2e25', 1),
};

// ---------- floors ----------
const carpetTex = canvasTex(256, 256, (g, w, h) => {
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 9000; i++) { const v = 205 + (rnd() * 50 | 0); g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(rnd() * w, rnd() * h, 1 + rnd() * 1.5, 1 + rnd() * 1.5); }
});
carpetTex.wrapS = carpetTex.wrapT = THREE.RepeatWrapping; carpetTex.repeat.set(1.4, 1.4);
const floorMats = [];
S.floors.forEach((f, i) => {
  const rc = typeof f.r === 'string' ? f.r : (f.c || '#8f8b85');   // r = realistic floor colour; c = the plan tint
  const m = std(rc, 0.95, { map: carpetTex, polygonOffset: i > 0, polygonOffsetFactor: -i, polygonOffsetUnits: -2 * i });
  m.userData = { c: f.c || rc, r: rc };
  floorMats.push(m);
  const mesh = new THREE.Mesh(flatGeo(f.p, 0.001), m);
  mesh.receiveShadow = true;
  scene.add(mesh);
});

// ---------- prisms (walls, millwork, counter...) merged by material + state ----------
const groups = new Map();
for (const p of S.prisms) {
  const mk = (p.m === 'wall' && p.s === 'new') ? 'wallNew' : p.m;
  const key = `${mk}|${p.s || ''}|${p.k}`;
  if (!groups.has(key)) groups.set(key, { mk, s: p.s, k: p.k, geos: [] });
  groups.get(key).geos.push(prismGeo(p.p, p.z0, p.z1));
}
const occluders = [], workOnly = [];
for (const g of groups.values()) {
  const mesh = new THREE.Mesh(merge(g.geos), MAT[g.mk] || MAT.wall);
  const solid = !['glass', 'led'].includes(g.k) && !['demo', 'opt'].includes(g.s);
  mesh.castShadow = solid && g.k !== 'slab';
  mesh.receiveShadow = g.k !== 'led';
  if (g.s === 'demo' || g.s === 'opt') workOnly.push(mesh);
  if (solid && ['wall', 'wallNew', 'ext', 'shaft'].includes(g.mk)) occluders.push(mesh);
  scene.add(mesh);
}
// columns
{
  const geos = S.cyl.map(c => new THREE.CylinderGeometry(c.r, c.r, c.z1 - c.z0, 28).translate(c.x, (c.z0 + c.z1) / 2, c.y));
  if (geos.length) { const mesh = new THREE.Mesh(merge(geos), MAT.column); mesh.castShadow = mesh.receiveShadow = true; scene.add(mesh); occluders.push(mesh); }
}

// ---------- glass (with an optional frosted band, `fr`) ----------
for (const g of S.glass) {
  const dx = g.b[0] - g.a[0], dy = g.b[1] - g.a[1], L = Math.hypot(dx, dy), yaw = Math.atan2(dx, dy) - Math.PI / 2;
  const cx = (g.a[0] + g.b[0]) / 2, cy = (g.a[1] + g.b[1]) / 2;
  const pane = new THREE.Mesh(placed(box(L, g.z1 - g.z0, 0.012, 0, (g.z0 + g.z1) / 2, 0), cx, cy, yaw), MAT.glass);
  scene.add(pane);
  const rails = [box(L, 0.035, g.t, 0, g.z0 + 0.0175, 0), box(L, 0.035, g.t, 0, g.z1 - 0.0175, 0), box(0.035, g.z1 - g.z0, g.t, -L / 2 + 0.0175, (g.z0 + g.z1) / 2, 0), box(0.035, g.z1 - g.z0, g.t, L / 2 - 0.0175, (g.z0 + g.z1) / 2, 0)];
  const fr = new THREE.Mesh(placed(merge(rails), cx, cy, yaw), MAT.frame); fr.castShadow = true; scene.add(fr);
  if (g.fr) scene.add(new THREE.Mesh(placed(box(L - 0.07, g.fr[1] - g.fr[0], 0.016, 0, (g.fr[0] + g.fr[1]) / 2, 0), cx, cy, yaw), MAT.frost));
}

// ---------- doors ----------
for (const d of S.doors) {
  const ux0 = d.o[0] - d.h[0], uy0 = d.o[1] - d.h[1], L = Math.hypot(ux0, uy0), ux = ux0 / L, uy = uy0 / L;
  const a = (d.a ?? 70) * Math.PI / 180, vx = ux * Math.cos(a) + d.sw[0] * Math.sin(a), vy = uy * Math.cos(a) + d.sw[1] * Math.sin(a);
  const z1 = d.z1 ?? 2.13;                                         // 7 ft leaf unless the scene says otherwise
  const g = placed(box(L - 0.01, z1, 0.04, 0, z1 / 2, 0), d.h[0] + vx * L / 2, d.h[1] + vy * L / 2, Math.atan2(vx, vy) - Math.PI / 2);
  const mesh = new THREE.Mesh(g, MAT[d.m] || MAT.door); mesh.castShadow = mesh.receiveShadow = true; scene.add(mesh);
}

// ---------- furniture ----------
function instanced(geo, mat, items) {
  if (!items.length) return;
  const im = new THREE.InstancedMesh(geo, mat, items.length);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0), one = new THREE.Vector3(1, 1, 1);
  items.forEach((c, i) => im.setMatrixAt(i, m4.compose(new THREE.Vector3(c.x, 0, c.y), q.setFromAxisAngle(up, yawTo(c.f[0], c.f[1])), one)));
  im.castShadow = im.receiveShadow = true; scene.add(im);
}
// task chair, facing local +z
instanced(merge([
  new THREE.CylinderGeometry(0.29, 0.29, 0.03, 20).translate(0, 0.06, 0),
  new THREE.CylinderGeometry(0.025, 0.025, 0.38, 10).translate(0, 0.26, 0),
  box(0.48, 0.07, 0.47, 0, 0.47, 0.02),
  box(0.46, 0.46, 0.05, 0, 0.78, -0.22).rotateX(0),
]), MAT.chair, S.chairs);
// lounge chair
instanced(merge([
  box(0.78, 0.40, 0.74, 0, 0.20, 0.02),
  box(0.78, 0.42, 0.16, 0, 0.61, -0.31),
  box(0.13, 0.22, 0.74, -0.325, 0.51, 0.02), box(0.13, 0.22, 0.74, 0.325, 0.51, 0.02),
]), MAT.lounge, S.lounges);
// desks
{
  const geos = [];
  for (const { r } of S.desks) {
    const [x1, y1, x2, y2] = r, w = x2 - x1, d = y2 - y1, cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
    geos.push(box(w, 0.03, d, cx, M.DESK_H - 0.015, cy));
    if (w >= d) { geos.push(box(0.03, M.DESK_H - 0.03, d - 0.08, x1 + 0.04, (M.DESK_H - 0.03) / 2, cy), box(0.03, M.DESK_H - 0.03, d - 0.08, x2 - 0.04, (M.DESK_H - 0.03) / 2, cy)); }
    else { geos.push(box(w - 0.08, M.DESK_H - 0.03, 0.03, cx, (M.DESK_H - 0.03) / 2, y1 + 0.04), box(w - 0.08, M.DESK_H - 0.03, 0.03, cx, (M.DESK_H - 0.03) / 2, y2 - 0.04)); }
  }
  if (geos.length) { const mesh = new THREE.Mesh(merge(geos), MAT.desk); mesh.castShadow = mesh.receiveShadow = true; scene.add(mesh); }
}
// tables: rounded oak tops on two dark legs
for (const t of S.tables) {
  const [x1, y1, x2, y2] = t.r, rad = t.rad, s = new THREE.Shape();
  s.moveTo(x1 + rad, -y1); s.lineTo(x2 - rad, -y1); s.absarc(x2 - rad, -y1 - rad, rad, Math.PI / 2, 0, true);
  s.lineTo(x2, -y2 + rad); s.absarc(x2 - rad, -y2 + rad, rad, 0, -Math.PI / 2, true);
  s.lineTo(x1 + rad, -y2); s.absarc(x1 + rad, -y2 + rad, rad, -Math.PI / 2, -Math.PI, true);
  s.lineTo(x1, -y1 - rad); s.absarc(x1 + rad, -y1 - rad, rad, Math.PI, Math.PI / 2, true);
  const top = new THREE.ExtrudeGeometry(s, { depth: 0.04, bevelEnabled: false, curveSegments: 10 }); top.rotateX(-Math.PI / 2); top.translate(0, 0.72, 0);
  const tm = new THREE.Mesh(top, MAT.oak); tm.castShadow = tm.receiveShadow = true; scene.add(tm);
  const w = x2 - x1, d = y2 - y1, cx = (x1 + x2) / 2, cy = (y1 + y2) / 2, legs = [];
  if (w >= d) for (const f of [0.25, 0.75]) legs.push(box(0.1, 0.72, d - 0.45, x1 + w * f, 0.36, cy));
  else for (const f of [0.25, 0.75]) legs.push(box(w - 0.45, 0.72, 0.1, cx, 0.36, y1 + d * f));
  const lm = new THREE.Mesh(merge(legs), MAT.leg); lm.castShadow = true; scene.add(lm);
}
// desk monitors
{
  const geos = S.monitors.map(m => placed(merge([box(0.56, 0.33, 0.025, 0, M.DESK_H + 0.32, 0), box(0.05, 0.16, 0.03, 0, M.DESK_H + 0.08, -0.03), box(0.22, 0.012, 0.17, 0, M.DESK_H + 0.006, -0.03)]), m.x, m.y, yawTo(m.f[0], m.f[1])));
  if (geos.length) { const mesh = new THREE.Mesh(merge(geos), MAT.mon); mesh.castShadow = true; scene.add(mesh); }
}
// merged-by-material helper
function addMerged(byMat) {
  for (const [k, geos] of Object.entries(byMat)) if (geos.length) {
    const mesh = new THREE.Mesh(merge(geos), MAT[k] || MAT.dark); mesh.castShadow = !['bottle'].includes(k); mesh.receiveShadow = true; scene.add(mesh);
  }
}
// cylinders: dumbbells, bars, bottles
{
  const by = {};
  for (const c of S.cylm || []) {
    const g = new THREE.CylinderGeometry(c.r, c.r2 ?? c.r, c.l, c.seg || 16);
    if (c.ax === 'x') g.rotateZ(Math.PI / 2); else if (c.ax === 'y') g.rotateX(Math.PI / 2);
    (by[c.m] ??= []).push(g.translate(c.c[0], c.c[2], c.c[1]));
  }
  addMerged(by);
}
// round tables: oak top, pedestal, base
{
  const by = {};
  for (const t of S.rounds || []) {
    (by[t.m || 'oak'] ??= []).push(new THREE.CylinderGeometry(t.r, t.r, 0.035, 40).translate(t.x, t.h - 0.0175, t.y));
    (by.leg ??= []).push(new THREE.CylinderGeometry(0.035, 0.035, t.h - 0.035, 12).translate(t.x, (t.h - 0.035) / 2, t.y),
      new THREE.CylinderGeometry(t.r * 0.5, t.r * 0.55, 0.02, 32).translate(t.x, 0.01, t.y));
  }
  addMerged(by);
}
// armchairs: soft rounded fabric, oak feet, facing local +z
if ((S.armchairs || []).length) {
  const rb = (w, h, d, x, y, z, r = 0.05) => new RoundedBoxGeometry(w, h, d, 3, r).translate(x, y, z);
  instanced(merge([rb(0.80, 0.22, 0.78, 0, 0.21, 0.0), rb(0.56, 0.12, 0.62, 0, 0.36, 0.06, 0.04), rb(0.80, 0.50, 0.18, 0, 0.55, -0.30, 0.06),
    rb(0.13, 0.30, 0.74, -0.335, 0.42, 0.0, 0.05), rb(0.13, 0.30, 0.74, 0.335, 0.42, 0.0, 0.05)]), MAT.fabric, S.armchairs);
  instanced(merge([-1, 1].flatMap(sx => [-1, 1].map(sz => new THREE.CylinderGeometry(0.022, 0.016, 0.1, 10).translate(sx * 0.33, 0.05, sz * 0.32)))), MAT.oak, S.armchairs);
}
// bistro chairs: oak round seat and back rail on dark steel legs
if ((S.bistro || []).length) {
  instanced(merge([new THREE.CylinderGeometry(0.2, 0.2, 0.035, 28).translate(0, 0.46, 0), box(0.36, 0.07, 0.025, 0, 0.8, -0.19)]), MAT.oak, S.bistro);
  instanced(merge([...[-1, 1].flatMap(sx => [-1, 1].map(sz => new THREE.CylinderGeometry(0.012, 0.012, 0.44, 8).translate(sx * 0.13, 0.22, sz * 0.13))),
    ...[-1, 1].map(sx => new THREE.CylinderGeometry(0.011, 0.011, 0.36, 8).translate(sx * 0.15, 0.64, -0.18))]), MAT.leg, S.bistro);
}
// plants: tapered planter, soil, faceted foliage
{
  const by = {};
  for (const p of S.plants || []) {
    const s = p.s || 1;
    (by.planter ??= []).push(new THREE.CylinderGeometry(0.19 * s, 0.15 * s, 0.42 * s, 24).translate(p.x, 0.21 * s, p.y));
    (by.soil ??= []).push(new THREE.CylinderGeometry(0.17 * s, 0.17 * s, 0.01, 20).translate(p.x, 0.405 * s, p.y));
    (by.leg ??= []).push(new THREE.CylinderGeometry(0.012, 0.016, 0.5 * s, 6).translate(p.x, 0.62 * s, p.y));
    for (let i = 0; i < 11; i++) {
      const a = rnd() * Math.PI * 2, rr = (0.04 + rnd() * 0.16) * s, h = (0.62 + rnd() * 0.6) * s, sz = (0.1 + rnd() * 0.09) * s;
      const g = new THREE.IcosahedronGeometry(sz, 1).scale(1, 1.25, 1).translate(p.x + Math.cos(a) * rr, h, p.y + Math.sin(a) * rr);
      (by[i % 3 ? 'leaf' : 'leaf2'] ??= []).push(g);
    }
  }
  addMerged(by);
}
// wall mirrors: live reflections, thin black frame
for (const m of S.mirrors || []) {
  const L = Math.hypot(m.b[0] - m.a[0], m.b[1] - m.a[1]), hh = m.z1 - m.z0, cx = (m.a[0] + m.b[0]) / 2, cy = (m.a[1] + m.b[1]) / 2, yaw = yawTo(m.nv[0], m.nv[1]);
  const mir = new Reflector(new THREE.PlaneGeometry(L, hh), { color: 0xb8bebe, textureWidth: innerWidth * DPR, textureHeight: innerHeight * DPR, clipBias: 0.003, multisample: 4 });
  mir.position.set(cx + m.nv[0] * 0.012, (m.z0 + m.z1) / 2, cy + m.nv[1] * 0.012); mir.rotation.y = yaw; scene.add(mir);
  const zc = (m.z0 + m.z1) / 2, f = 0.025;
  const fr = placed(merge([box(L + 2 * f, f, 0.02, 0, m.z1 + f / 2, 0), box(L + 2 * f, f, 0.02, 0, m.z0 - f / 2, 0), box(f, hh, 0.02, -L / 2 - f / 2, zc, 0), box(f, hh, 0.02, L / 2 + f / 2, zc, 0)]),
    cx + m.nv[0] * 0.01, cy + m.nv[1] * 0.01, yaw);
  const fm = new THREE.Mesh(fr, MAT.frame); fm.castShadow = true; scene.add(fm);
}

// ---------- ceiling: drop-in 2x2 tiles in the existing grid ----------
const tileTex = canvasTex(512, 512, (g, w) => {
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, w);
  for (let i = 0; i < 2600; i++) { const v = 232 + (rnd() * 18 | 0); g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(rnd() * w, rnd() * w, 1 + rnd() * 3, 1); }
  const b = 10;                                     // 1-inch T-bar in a 24-inch tile, split over both edges
  g.fillStyle = '#e4e2de'; g.fillRect(0, 0, w, b); g.fillRect(0, w - b, w, b); g.fillRect(0, 0, b, w); g.fillRect(w - b, 0, b, w);
  g.fillStyle = '#c9c6c1'; g.fillRect(b, b, w - 2 * b, 2); g.fillRect(b, w - b - 2, w - 2 * b, 2); g.fillRect(b, b, 2, w - 2 * b); g.fillRect(w - b - 2, b, 2, w - 2 * b);
});
tileTex.wrapS = tileTex.wrapT = THREE.RepeatWrapping;
const ceilGroup = new THREE.Group(); scene.add(ceilGroup);
for (const z of S.ceil) {
  const g = flatGeo(z.p, H - 0.002), pos = g.attributes.position, uv = g.attributes.uv;
  for (let i = 0; i < pos.count; i++) uv.setXY(i, (pos.getX(i) - z.o[0]) / T, (pos.getZ(i) - z.o[1]) / T);
  const col = new THREE.Color(z.c);
  const m = std(col, 0.95, { map: tileTex, side: THREE.DoubleSide, emissive: col, emissiveIntensity: TUNE.ceilGlow, emissiveMap: tileTex,
    polygonOffset: !z.base, polygonOffsetFactor: z.base ? 0 : -1, polygonOffsetUnits: z.base ? 0 : -4 });
  const mesh = new THREE.Mesh(g, m); mesh.castShadow = true; mesh.receiveShadow = false; mesh.userData.ceil = true;
  ceilGroup.add(mesh);
}

// ---------- pot lights: 3000K wafers; glowing discs + a fixed pool of spotlights moved to the pots in view ----------
const POTC = new THREE.Color(1, 0.88, 0.74);
const NP = Math.max(S.pots.length, 1);
const potDisc = new THREE.InstancedMesh(new THREE.CircleGeometry(0.058, 28).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: POTC.clone().multiplyScalar(7) }), NP);
const potTrim = new THREE.InstancedMesh(new THREE.RingGeometry(0.058, 0.074, 28).rotateX(Math.PI / 2), std('#f6f6f4', 0.4), NP);
const rcpDisc = new THREE.InstancedMesh(new THREE.CircleGeometry(0.11, 24).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: '#f59e0b' }), NP);
{
  const m4 = new THREE.Matrix4();
  S.pots.forEach((p, i) => {
    potDisc.setMatrixAt(i, m4.makeTranslation(p.x, H - 0.0045, p.y));
    potTrim.setMatrixAt(i, m4.makeTranslation(p.x, H - 0.004, p.y));
    rcpDisc.setMatrixAt(i, m4.makeTranslation(p.x, H + 0.004, p.y));
  });
}
potDisc.count = potTrim.count = rcpDisc.count = S.pots.length;
ceilGroup.add(potDisc, potTrim);
scene.add(rcpDisc);
// accent pots (gimbal wafers) carry acc: [x, y], the wall point they wash; the rest are wide-beam
const accentOf = (p) => p.acc || null;
const POOL = 16, pool = [];
for (let i = 0; i < POOL; i++) {
  const L = new THREE.SpotLight(0xffe0c0, 0, 7, 1.0, 0.95, 2);
  L.castShadow = false; scene.add(L, L.target); pool.push(L);
}
const ray = new THREE.Raycaster(), frus = new THREE.Frustum(), sph = new THREE.Sphere(), m4p = new THREE.Matrix4(), vt = new THREE.Vector3(), vd = new THREE.Vector3();
function assignPools() {
  if (!state.ceil || state.rcp) { pool.forEach(L => { L.intensity = 0; }); return; }
  camera.updateMatrixWorld();
  frus.setFromProjectionMatrix(m4p.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
  const cp = camera.position, cand = [];
  for (const p of S.pots) {
    sph.center.set(p.x, 0.8, p.y); sph.radius = 1.9;
    if (!frus.intersectsSphere(sph)) continue;
    vt.set(p.x, 1.3, p.y); const d = cp.distanceTo(vt);
    ray.set(cp, vd.subVectors(vt, cp).normalize()); ray.far = Math.max(d - 0.05, 0.01);
    if (ray.intersectObjects(occluders, false).length) continue;
    const acc = accentOf(p);
    cand.push({ d: acc ? d - 3 : d, p, acc });
  }
  cand.sort((a, b) => a.d - b.d);
  pool.forEach((L, i) => {
    const c = cand[i];
    if (!c) { L.intensity = 0; return; }
    L.position.set(c.p.x, H - 0.03, c.p.y);
    if (c.acc) { L.target.position.set(c.acc[0], 0.35, c.acc[1]); L.angle = 0.55; L.penumbra = 0.85; L.intensity = TUNE.acc; }
    else { L.target.position.set(c.p.x, 0, c.p.y); L.angle = 1.0; L.penumbra = 0.95; L.intensity = TUNE.pot; }
    L.target.updateMatrixWorld();
  });
}

// ---------- paint, decal, screens, LED wash (textures need the logo images first) ----------
function wallPlane(a, b, nv, z0, z1, off, mat) {
  const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const g = placed(new THREE.PlaneGeometry(L, z1 - z0).translate(0, (z0 + z1) / 2, 0), (a[0] + b[0]) / 2 + nv[0] * off, (a[1] + b[1]) / 2 + nv[1] * off, yawTo(nv[0], nv[1]));
  const mesh = new THREE.Mesh(g, mat); mesh.receiveShadow = true; scene.add(mesh);
  return mesh;
}
const paintMat = {};
for (const p of S.paint) {
  const c = p.c || BR.accent || '#FFEE00';
  wallPlane(p.a, p.b, p.nv, p.z0, p.z1, 0.004, paintMat[c] ||= std(c, 0.85, { emissive: c, emissiveIntensity: 0.22 }));
}

function feedsTex() {
  return canvasTex(1024, 576, (g, w, h) => {
    g.fillStyle = '#0b0c0d'; g.fillRect(0, 0, w, h);
    const cols = 3, rows = 3, pw = w / cols, ph = h / rows;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x = c * pw + 3, y = r * ph + 3, tw = pw - 6, th = ph - 6, night = rnd() < 0.45;
      const gr = g.createLinearGradient(0, y, 0, y + th);
      gr.addColorStop(0, night ? '#1b2026' : '#59636b'); gr.addColorStop(0.55, night ? '#222830' : '#6f777c'); gr.addColorStop(1, night ? '#14171a' : '#3e4448');
      g.fillStyle = gr; g.fillRect(x, y, tw, th);
      g.save(); g.beginPath(); g.rect(x, y, tw, th); g.clip();
      const hz = y + th * (0.35 + rnd() * 0.2);
      g.fillStyle = night ? '#2a2f35' : '#7d8387';                 // ground plane in perspective
      g.beginPath(); g.moveTo(x, y + th); g.lineTo(x + tw * (0.1 + rnd() * 0.2), hz); g.lineTo(x + tw * (0.7 + rnd() * 0.25), hz); g.lineTo(x + tw, y + th); g.fill();
      for (let k = 0; k < 2 + (rnd() * 3 | 0); k++) {                // buildings / vehicles
        const bw = tw * (0.12 + rnd() * 0.3), bh = th * (0.12 + rnd() * 0.35), bx = x + rnd() * (tw - bw), by = hz - bh * (0.4 + rnd() * 0.6);
        g.fillStyle = night ? `rgb(${40 + rnd() * 25 | 0},${44 + rnd() * 25 | 0},${50 + rnd() * 25 | 0})` : `rgb(${105 + rnd() * 50 | 0},${110 + rnd() * 45 | 0},${112 + rnd() * 40 | 0})`;
        g.fillRect(bx, by, bw, bh);
      }
      if (night) { const lx = x + tw * rnd(), ly = y + th * 0.25; const rg = g.createRadialGradient(lx, ly, 0, lx, ly, th * 0.5); rg.addColorStop(0, 'rgba(255,214,150,0.55)'); rg.addColorStop(1, 'rgba(255,214,150,0)'); g.fillStyle = rg; g.fillRect(x, y, tw, th); }
      g.restore();
      g.fillStyle = 'rgba(0,0,0,0.45)'; g.fillRect(x + 6, y + 6, 92, 20);
      g.fillStyle = '#cfd6da'; g.font = '13px Helvetica Neue, Helvetica, Arial, sans-serif'; g.fillText(`CAM ${String(r * cols + c + 1 + (rnd() * 40 | 0)).padStart(2, '0')}`, x + 12, y + 21);
    }
  });
}
function logoScreenTex(img) {
  return canvasTex(1024, 576, (g, w, h) => {
    g.fillStyle = BR.screenBg || '#1C1C1C'; g.fillRect(0, 0, w, h);
    const lw = w * 0.36, lh = lw * img.naturalHeight / img.naturalWidth;
    g.drawImage(img, (w - lw) / 2, (h - lh) / 2, lw, lh);
  });
}
function buildScreens(white) {
  for (const s of S.screens) {
    const dx = s.b[0] - s.a[0], dy = s.b[1] - s.a[1], L = Math.hypot(dx, dy), ux = dx / L, uy = dy / L, gap = 0.012;
    const pw = (L - gap * (s.cols - 1)) / s.cols, ph = (s.z1 - s.z0 - gap * (s.rows - 1)) / s.rows, yaw = yawTo(s.f[0], s.f[1]);
    for (let c = 0; c < s.cols; c++) for (let r = 0; r < s.rows; r++) {
      const t = c * (pw + gap) + pw / 2, px = s.a[0] + ux * t + s.f[0] * s.d / 2, py = s.a[1] + uy * t + s.f[1] * s.d / 2, pz = s.z0 + r * (ph + gap) + ph / 2;
      const bez = new THREE.Mesh(placed(box(pw, ph, s.d, 0, pz, 0), px, py, yaw), MAT.mon); bez.castShadow = true; scene.add(bez);
      let fm;
      if (s.img === 'feeds') fm = new THREE.MeshStandardMaterial({ color: '#000000', roughness: 0.3, emissive: '#ffffff', emissiveMap: feedsTex(), emissiveIntensity: 0.95 });
      else if (s.img === 'logo' && white) fm = new THREE.MeshStandardMaterial({ color: '#000000', roughness: 0.3, emissive: '#ffffff', emissiveMap: logoScreenTex(white), emissiveIntensity: 0.9 });
      else fm = std('#0c0c0d', 0.12);
      scene.add(new THREE.Mesh(placed(new THREE.PlaneGeometry(pw - 0.02, ph - 0.02).translate(0, pz, s.d / 2 + 0.001), px, py, yaw), fm));
    }
  }
}
function buildLogo(char) {
  if (!S.logo || !char) return;
  const lg = S.logo, w = lg.w, h = w * char.naturalHeight / char.naturalWidth;   // never stretched: height from the asset's own ratio
  const tex = new THREE.Texture(char); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = renderer.capabilities.getMaxAnisotropy(); tex.needsUpdate = true;
  const mat = std('#ffffff', 0.7, { map: tex, alphaTest: 0.5 });
  const g = placed(new THREE.PlaneGeometry(w, h).translate(0, lg.zc, 0), lg.x + lg.nv[0] * 0.007, lg.y + lg.nv[1] * 0.007, yawTo(lg.nv[0], lg.nv[1]));
  const mesh = new THREE.Mesh(g, mat); mesh.receiveShadow = true; scene.add(mesh);
}
// LED wash (one strip or a list of them): additive gradient, brightest at the top
const LEDS = [].concat(S.led || []).filter(l => l && l.a && l.b);
if (LEDS.length) {
  const tex = canvasTex(256, 128, (g, w, h) => {
    const v = g.createLinearGradient(0, 0, 0, h);
    v.addColorStop(0, 'rgb(255,255,255)'); v.addColorStop(0.12, 'rgb(150,150,150)'); v.addColorStop(0.5, 'rgb(40,40,40)'); v.addColorStop(1, 'rgb(0,0,0)');
    g.fillStyle = v; g.fillRect(0, 0, w, h);
    const e = g.createLinearGradient(0, 0, w, 0);
    e.addColorStop(0, 'rgba(0,0,0,1)'); e.addColorStop(0.03, 'rgba(0,0,0,0)'); e.addColorStop(0.97, 'rgba(0,0,0,0)'); e.addColorStop(1, 'rgba(0,0,0,1)');
    g.fillStyle = e; g.fillRect(0, 0, w, h);
  });
  const mat = new THREE.MeshBasicMaterial({ map: tex, color: new THREE.Color(1, 0.72, 0.42).multiplyScalar(TUNE.led * 0.45), blending: THREE.AdditiveBlending, transparent: true, depthWrite: false });
  for (const l of LEDS) wallPlane(l.a, l.b, l.n, l.z0, l.z1, 0.002, mat);
}


// ---------- labels ----------
const labelObjs = S.labels.map(l => {
  const el = document.createElement('div'); el.className = 'lab';
  const b = document.createElement('b'); b.textContent = String(l.t ?? ''); el.append(b);
  if (l.s) { const sp = document.createElement('span'); sp.textContent = String(l.s); el.append(sp); }
  const o = new CSS2DObject(el); o.position.set(l.x, 1.0, l.y); scene.add(o); return o;
});

// ---------- composer: HDR target, bloom on the pot discs, tone map at the end ----------
const rt = new THREE.WebGLRenderTarget(innerWidth * DPR, innerHeight * DPR, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, rt);
composer.setPixelRatio(DPR);
composer.setSize(innerWidth, innerHeight);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), TUNE.bloom, 0.4, 3.0);
composer.addPass(bloom);
composer.addPass(new OutputPass());

// ---------- state, UI, hash ----------
const FIRST = S.views.overview ? 'overview' : Object.keys(S.views)[0];
const state = { view: FIRST, labels: true, work: false, ceil: false, col: false, rcp: false };
const $ = (s) => document.querySelector(s);
function apply() {
  ceilGroup.visible = state.ceil;
  rcpDisc.visible = state.ceil && state.rcp;
  lr.domElement.style.display = state.labels ? '' : 'none';
  labelObjs.forEach(o => { o.visible = state.labels; });
  workOnly.forEach(m => { m.visible = state.work; });
  MAT.wallNew.color.set(state.work ? NEWWALL : WALL);
  floorMats.forEach(m => m.color.set(state.col ? m.userData.c : m.userData.r));
  document.querySelectorAll('[data-t]').forEach(b => b.setAttribute('aria-pressed', String(!!state[b.dataset.t])));
  document.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === state.view)));
  const v = S.views[state.view]; if (v) $('#cap b').textContent = String(v.name || state.view);
  history.replaceState(null, '', `#view=${state.view}&labels=${+state.labels}&work=${+state.work}&ceil=${+state.ceil}&col=${+state.col}`);
  assignPools();
  requestRender();
}
function setView(name, opts = {}) {
  const v = S.views[name]; if (!v) return;
  state.view = name; state.rcp = !!v.rcp;
  camera.fov = v.fov || 50; camera.position.set(v.pos[0], v.pos[2], v.pos[1]);
  controls.target.set(v.tgt[0], v.tgt[2], v.tgt[1]);
  camera.updateProjectionMatrix(); controls.update();
  renderer.toneMappingExposure = TUNE.exposure * (v.exp ?? 1);
  state.ceil = !!(opts.ceil ?? v.ceil); state.labels = opts.labels ?? v.labels ?? true;
  if (opts.work != null) state.work = !!opts.work;
  if (opts.col != null) state.col = !!opts.col;
  apply();
}
function updateNear() {
  const d = camera.position.distanceTo(controls.target), n = Math.min(Math.max(d * 0.01, 0.03), 1);
  if (Math.abs(camera.near - n) > 1e-4) { camera.near = n; camera.updateProjectionMatrix(); }
}
function renderNow() { updateNear(); sky.position.copy(camera.position); composer.render(); lr.render(scene, camera); }
let pending = false;
function requestRender() { if (pending) return; pending = true; requestAnimationFrame(() => { pending = false; renderNow(); }); }
controls.addEventListener('change', requestRender);
controls.addEventListener('end', () => { if (state.view) { state.view = ''; document.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', 'false')); } assignPools(); requestRender(); });
addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight); lr.setSize(innerWidth, innerHeight);
  composer.setSize(innerWidth, innerHeight); bloom.setSize(innerWidth * DPR, innerHeight * DPR);
  requestRender();
});
const bar = $('#views');
for (const [k, v] of Object.entries(S.views)) {
  const vname = String(v.name || k);
  const b = document.createElement('button'); b.dataset.v = k; b.textContent = vname.split(':')[0].split(',')[0]; b.title = vname;

  b.addEventListener('click', () => setView(k)); bar.appendChild(b);
}
document.querySelectorAll('[data-t]').forEach(b => b.addEventListener('click', () => {
  const t = b.dataset.t; state[t] = !state[t];
  if (t === 'ceil' && !state.ceil) state.rcp = false;
  apply();
}));

// Free camera for scripted moves (the reel tweens with it). pos/tgt are plan [x, y, z], z = height.
// opts: exp (exposure multiplier), ceil, labels. Renders before returning.
function setCam(pos, tgt, fov, opts = {}) {
  state.view = ''; state.rcp = false;
  camera.fov = fov; camera.position.set(pos[0], pos[2], pos[1]);
  controls.target.set(tgt[0], tgt[2], tgt[1]);
  camera.updateProjectionMatrix(); controls.update();
  renderer.toneMappingExposure = TUNE.exposure * (opts.exp ?? 1);
  const ceil = opts.ceil ?? state.ceil, labels = opts.labels ?? state.labels;
  if (ceil !== state.ceil || labels !== state.labels) { state.ceil = !!ceil; state.labels = !!labels; apply(); }
  else assignPools();
  renderNow();
}

window.setView = setView;
window.setCam = setCam;
window.renderNow = renderNow;
window.setShot = (on) => { document.body.classList.toggle('shot', !!on); requestRender(); };
window.retune = (o) => {
  Object.assign(TUNE, o);
  sun.intensity = TUNE.sun; hemi.intensity = TUNE.hemi; scene.environmentIntensity = TUNE.env;
  renderer.toneMappingExposure = TUNE.exposure; bloom.strength = TUNE.bloom;
  ceilGroup.children.forEach(m => { if (m.userData.ceil) m.material.emissiveIntensity = TUNE.ceilGlow; });
  assignPools(); renderNow();
};
window.__tune = TUNE;

const opt = (src) => (src ? loadImg(src).catch(() => null) : Promise.resolve(null));
Promise.all([opt(BR.decal), opt(BR.screen)]).then(([char, white]) => {
  buildLogo(char); buildScreens(white);
  const h = Object.fromEntries(location.hash.slice(1).split('&').filter(Boolean).map(kv => kv.split('=')));
  const flag = (k) => (h[k] == null ? undefined : h[k] === '1');
  setView(S.views[h.view] ? h.view : FIRST, { labels: flag('labels'), ceil: flag('ceil'), work: flag('work'), col: flag('col') });
  renderNow();
  window.__ready = true;
});
