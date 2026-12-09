#!/usr/bin/env python3
"""fit_sketch.py - draw a scaled, dimensioned "will it fit?" sketch from a JSON spec.

    python3 tools/fit_sketch.py <spec.json> <out.png>

Units are metres; plan x runs right, y runs down. Spec (top level):
  title            string, bold header                      (optional)
  captions         list of strings, wrapped in the footer   (optional)
  accuracy         string, ALWAYS printed in the footer     ("Accuracy: " is prefixed unless
                                                            the string already starts with it;
                                                            a default is used if missing)
  scale_px_per_m   pixels per metre, default 200
  items            list, drawn in order (later items paint over earlier ones)

Every item has "type" and optional "label" (string), "sublabel" (string or list of
lines), "label_at" [x,y] (centre of the label block), "colour", "text_colour",
"size" (label font px). Items:
  room       {rect:[x0,y0,x1,y1]}  floor tint, no outline (colour default #f4f4f4)
  fixture    {rect}  filled box + outline (colour = fill, "outline": colour|null);
             label centred in the rect; text goes white on dark fills
  clearance  {rect}  dashed outline (use for "space needed to load/open/walk")
  hatch      {rect}  diagonal hatch (existing thing left in place)
  wall       {pts:[[x,y],...], thickness (m), style}  thick polyline centred on pts.
             style: exterior (blue) | existing (black) | new (orange, so new work
             stands out) | shared (grey). Doorways are simply GAPS between wall
             items; keep walls orthogonal. Default thickness: exterior .12,
             existing .03, new .10, shared .20.
  door       {hinge:[x,y], leaf, closed_dir, open_dir, style: new|existing}
             closed_dir/open_dir are "N","S","E","W" or [dx,dy]: where the leaf
             lies when shut / when open. Draws both leaves and the quarter arc.
  glass      {pts}  glass screen line
  dim        {a:[x,y], b:[x,y], text, offset}  red dimension line with end ticks;
             axis-aligned only; offset in metres perpendicular to the line,
             + = down/right, - = up/left; text sits on the outer side.
  text       {label, label_at}  free label (white halo so lines never strike it)
Canvas auto-fits all content; a wall-style legend and a 1 m scale bar are added.
"""
import json, math, sys
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

INK, RED, GREEN = '#1c1c1c', '#c00000', '#2b8a3e'
WALLS = {'exterior': ('#00a9e0', .12, '#0077a0'), 'existing': (INK, .03, '#555555'),
         'new': ('#d9480f', .10, '#b23a0a'), 'shared': ('#9a9a9a', .20, '#555555'),
         'demo': ('#e5484d', .10, '#b02a2e')}
DIRS = {'N': (0, -1), 'S': (0, 1), 'E': (1, 0), 'W': (-1, 0)}
DEFAULT_ACC = 'Accuracy: not stated - tape-measure before buying anything.'
_fonts = {}

def font(size, bold=False):
    k = (size, bold)
    if k not in _fonts:
        try: _fonts[k] = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', size, index=1 if bold else 0)
        except (OSError, ValueError): _fonts[k] = ImageFont.load_default(size=size)
    return _fonts[k]

def lum(c, what='an item'):
    try: r, g, b = ImageColor.getrgb(str(c))[:3]
    except ValueError: sys.exit(f"fit_sketch: {what} has colour {c!r}; use #rrggbb, #rgb or a CSS colour name")
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255

def vec(v):
    if isinstance(v, str): return DIRS[v.upper()]
    n = math.hypot(*v) or 1; return (v[0] / n, v[1] / n)

def wrap(text, f, maxw, d):
    out, cur = [], ''
    for w in str(text).split():
        t = (cur + ' ' + w).strip()
        if cur and d.textlength(t, font=f) > maxw: out.append(cur); cur = w
        else: cur = t
    return out + [cur] if cur else out

class Sketch:
    def __init__(s, spec):
        s.spec, s.K = spec, float(spec.get('scale_px_per_m', 200))
        pts, leaf = [], 0
        for it in spec.get('items', []):
            for k in ('pts', 'rect', 'hinge', 'a', 'b', 'label_at'):
                if k in it:
                    v = it[k]; v = [v] if k != 'pts' and k != 'rect' else v
                    if k == 'rect': v = [v[:2], v[2:]]
                    pts += [tuple(p) for p in v]
            leaf = max(leaf, it.get('leaf', 0))
        if not pts: sys.exit('spec has no drawable items')
        m = 3 + leaf; xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        s.x0, s.y0 = min(xs) - m, min(ys) - m
        w, h = int((max(xs) - min(xs) + 2 * m) * s.K), int((max(ys) - min(ys) + 2 * m) * s.K)
        if w * h > 80e6: sys.exit('canvas too large - check scale_px_per_m / coordinates')
        s.im = Image.new('RGB', (w, h), 'white'); s.d = ImageDraw.Draw(s.im)

    def P(s, x, y): return ((x - s.x0) * s.K, (y - s.y0) * s.K)

    def T(s, xy, text, size, col, anchor='mm', halo=True, bold=False):
        kw = {'stroke_width': 3, 'stroke_fill': 'white'} if halo else {}
        s.d.text(xy, text, fill=col, font=font(size, bold), anchor=anchor, **kw)

    def lbl(s, it, at, col, halo=True, size=13):
        col = it.get('text_colour', col)
        sub = it.get('sublabel', []); sub = [sub] if isinstance(sub, str) else sub
        ls = ([(str(it['label']), it.get('size', size))] if it.get('label') else []) + \
             [(str(t), max(it.get('size', size) - 2, 11)) for t in sub]
        if not ls: return
        hs = [f + 6 for _, f in ls]; cx, cy = s.P(*it.get('label_at', at)); y = cy - sum(hs) / 2
        for (t, f), h in zip(ls, hs): s.T((cx, y + h / 2), t, f, col, halo=halo); y += h

    def rect(s, it):
        x0, y0, x1, y1 = it['rect']
        a, b = s.P(min(x0, x1), min(y0, y1)), s.P(max(x0, x1), max(y0, y1))
        return a, b, ((x0 + x1) / 2, (y0 + y1) / 2)

    def room(s, it):
        fx = it['type'] == 'fixture'
        fill = it.get('colour', '#dddddd' if fx else '#f4f4f4')
        out = it.get('outline', INK) if fx else it.get('outline')
        ink = INK if lum(fill, it.get('label') or it.get('name') or 'an item') > .45 else 'white'
        a, b, c = s.rect(it); s.d.rectangle([a, b], fill=fill, outline=out, width=2 if out else 0)
        s.lbl(it, c, ink, halo=False, size=14 if fx else 13)

    def clearance(s, it):
        a, b, c = s.rect(it); col = it.get('colour', GREEN)
        for p, q in (((a[0], a[1]), (b[0], a[1])), ((b[0], a[1]), b), (b, (a[0], b[1])), ((a[0], b[1]), a)):
            n = math.hypot(q[0] - p[0], q[1] - p[1]); i = 0
            while i < n:
                j = min(i + 9, n); t0, t1 = i / n, j / n
                s.d.line([(p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0),
                          (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)], fill=col, width=2)
                i += 14
        s.lbl(it, c, col)

    def hatch(s, it):
        a, b, c = s.rect(it); w, h = int(b[0] - a[0]), int(b[1] - a[1])
        lay = Image.new('RGB', (w, h), it.get('fill', '#f4f4f4')); ld = ImageDraw.Draw(lay)
        for i in range(-h, w, 12): ld.line([(i, 0), (i + h, h)], fill=it.get('colour', '#c8c8c8'), width=1)
        s.im.paste(lay, (int(a[0]), int(a[1]))); s.lbl(it, c, '#555555')

    def wall(s, it):
        st = it.get('style', 'existing')
        if st not in WALLS: sys.exit(f"fit_sketch: wall style {st!r}; use one of {', '.join(WALLS)}")
        col0, th0, tc = WALLS[st]
        col, h = it.get('colour', col0), it.get('thickness', th0) * s.K / 2
        p = [s.P(*q) for q in it['pts']]
        for a, b in zip(p, p[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1; nx, ny = -(b[1] - a[1]) / L * h, (b[0] - a[0]) / L * h
            s.d.polygon([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)], fill=col)
        for v in p[1:-1]: s.d.rectangle([v[0] - h, v[1] - h, v[0] + h, v[1] + h], fill=col)
        s.lbl(it, it['pts'][0], tc, size=12)

    def door(s, it):
        hx, hy = s.P(*it['hinge']); R = it['leaf'] * s.K; c, o = vec(it['closed_dir']), vec(it['open_dir'])
        new = it.get('style', 'existing') == 'new'; col = it.get('colour', GREEN if new else '#888888')
        s.d.line([(hx, hy), (hx + c[0] * R, hy + c[1] * R)], fill=col, width=4)
        s.d.line([(hx, hy), (hx + o[0] * R, hy + o[1] * R)], fill=col, width=2)
        ac, ao = (math.degrees(math.atan2(v[1], v[0])) % 360 for v in (c, o))
        st, en = (ac, ao) if (ao - ac) % 360 <= 180 else (ao, ac)
        if en <= st: en += 360
        s.d.arc([hx - R, hy - R, hx + R, hy + R], st, en, fill=col, width=2)
        s.lbl(it, it['hinge'], col, size=12)

    def glass(s, it):
        s.d.line([s.P(*q) for q in it['pts']], fill=it.get('colour', '#5aa9d6'), width=3)
        s.lbl(it, it['pts'][0], '#2a6f97', size=12)

    def dim(s, it):
        a, b, off = s.P(*it['a']), s.P(*it['b']), it.get('offset', -0.15) * s.K
        horiz = abs(b[0] - a[0]) >= abs(b[1] - a[1])
        if horiz: a, b = (a[0], a[1] + off), (b[0], b[1] + off)
        else: a, b = (a[0] + off, a[1]), (b[0] + off, b[1])
        s.d.line([a, b], fill=RED, width=1)
        for p in (a, b):
            s.d.line([(p[0], p[1] - 5), (p[0], p[1] + 5)] if horiz else [(p[0] - 5, p[1]), (p[0] + 5, p[1])], fill=RED, width=2)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if horiz: s.T((mx, my + (8 if off > 0 else -8)), it['text'], 13, RED, 'mt' if off > 0 else 'mb')
        else: s.T((mx + (8 if off > 0 else -8), my), it['text'], 13, RED, 'lm' if off > 0 else 'rm')

    def text(s, it): s.lbl(it, it.get('label_at', [0, 0]), it.get('colour', INK), size=it.get('size', 13))

    def render(s):
        H = {'room': s.room, 'fixture': s.room, 'clearance': s.clearance, 'hatch': s.hatch, 'wall': s.wall,
             'door': s.door, 'glass': s.glass, 'dim': s.dim, 'text': s.text}
        for n, it in enumerate(s.spec.get('items', [])):
            try: H[it['type']](it)
            except KeyError as e: sys.exit(f'item {n} ({it.get("type")}): missing/unknown key {e}')
        m = np.asarray(s.im.convert('L')) < 250; ys, xs = np.where(m); pad = 36
        if not xs.size: return s.im, []                 # everything drawn in near-white: keep the whole canvas
        plan = s.im.crop((max(xs.min() - pad, 0), max(ys.min() - pad, 0), xs.max() + pad, ys.max() + pad))

        return plan, [it.get('style', 'existing') for it in s.spec['items'] if it['type'] == 'wall']

def main():
    if len(sys.argv) != 3: sys.exit(__doc__)
    try:
        with open(sys.argv[1], encoding='utf-8') as f:
            spec = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"fit_sketch: can't read {sys.argv[1]}: {e}")
    sk = Sketch(spec); plan, styles = sk.render()
    sd = ImageDraw.Draw(Image.new('RGB', (1, 1))); W = max(plan.width, 820); mw = W - 80
    head = wrap(spec.get('title', ''), font(22, True), mw, sd)
    caps = [l for c in spec.get('captions', []) for l in wrap(c, font(13), mw, sd)]
    a = (spec.get('accuracy') or '').strip()
    if a and not a.lower().startswith('accuracy'):
        a = 'Accuracy: ' + a
    acc = wrap(a or DEFAULT_ACC, font(13, True), mw, sd)
    hh = 20 + 30 * len(head) if head else 8
    H = hh + plan.height + 12 + 20 * len(caps) + 8 + 20 * len(acc) + 40
    out = Image.new('RGB', (W, H), 'white'); d = ImageDraw.Draw(out)
    for i, l in enumerate(head): d.text((40, 16 + 30 * i), l, fill=INK, font=font(22, True))
    out.paste(plan, ((W - plan.width) // 2, hh)); y = hh + plan.height + 12
    for l in caps: d.text((40, y), l, fill=INK, font=font(13)); y += 20
    y += 8
    for l in acc: d.text((40, y), l, fill=RED, font=font(13, True)); y += 20
    x = 40; y += 12
    for st in dict.fromkeys(styles):
        d.rectangle([x, y - 6, x + 22, y + 6], fill=WALLS[st][0]); d.text((x + 30, y), st + ' wall', fill='#555555', font=font(12), anchor='lm')
        x += 50 + d.textlength(st + ' wall', font=font(12))
    bx = W - 40 - sk.K; d.line([(bx, y), (bx + sk.K, y)], fill=INK, width=2)
    for px in (bx, bx + sk.K): d.line([(px, y - 5), (px, y + 5)], fill=INK, width=2)
    d.text((bx - 8, y), '1 m', fill=INK, font=font(12), anchor='rm')
    out.save(sys.argv[2]); print(f'wrote {sys.argv[2]} ({W}x{H})')

if __name__ == '__main__': main()
