"""Order Up VR: measure every kitchen interior from its real geometry (dumped by rpcs3.exe --ouvr-lobby-test).

    python tools/re/interiors.py <geo folder with r_K.bin> <layouts.txt> <out folder>

Per kitchen: a top-down height map around its station row (PNG), the heights of the surfaces at each station and
around them (floor, counter tops, cooking surfaces), and the free floor on the chef's side of the row. Units are the
game's own (the layout's).
"""
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

PLACES = {0: 'cca045da', 1: '2d1cd440', 2: 'b95ae814', 3: 'baa69b86', 4: '906a2b6d', 5: '4a13fc83', 6: 'bdad35ad',
          7: '8c524289', 8: '6ce6f2f7'}
STATION = re.compile(r'^(cutting_area2?|grill_0\d|fryer2?|griddle_0\d)$')


def load(path):
    b = open(path, 'rb').read()
    nv, ni, nb, npic = struct.unpack_from('<4I', b, 0)
    sp = struct.unpack_from('<5f', b, 16)
    vsize = (len(b) - 36) // max(nv, 1)
    # the vertex: position first (3 floats); its size from the file layout (36 bytes: p, colour, uv)
    vsize = 36
    v = np.frombuffer(b, dtype=np.float32, count=nv * 9, offset=36).reshape(nv, 9)[:, :3]
    idx = np.frombuffer(b, dtype=np.uint32, count=ni, offset=36 + nv * vsize)
    return v.copy(), idx.reshape(-1, 3).copy(), sp


def layouts(path):
    out = {}
    for ln in open(path, encoding='latin1'):
        m = re.match(r'(\w{8})/\w{8} \d+ things: (.*)$', ln.strip())
        if not m:
            continue
        items = re.findall(r'([^()]+?)\(([-\d.]+),([-\d.]+),([-\d.]+)\)\s*', m.group(2))
        out.setdefault(m.group(1), []).append([(n.strip(), float(x), float(y), float(z)) for n, x, y, z in items])
    return out


def main():
    geo, lay_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    lays = layouts(lay_path)
    report = []
    for k, pkg in PLACES.items():
        f = os.path.join(geo, 'r_%d.bin' % k)
        if not os.path.exists(f) or pkg not in lays:
            continue
        v, tri, sp = load(f)
        nodes = [n for L in lays[pkg] for n in L]
        st = [n for n in nodes if STATION.match(n[0])]
        if len(st) < 2:
            report.append('%s: no station row in the layout' % pkg)
            continue
        sx = np.array([n[1] for n in st]); sz = np.array([n[3] for n in st])
        cx, cz = sx.mean(), sz.mean()
        # sample every triangle densely (5 cm)
        A, B, Cc = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
        n = np.cross(B - A, Cc - A)
        nl = np.linalg.norm(n, axis=1) + 1e-9
        ny = n[:, 1] / nl
        R = 9.0
        cell = 0.05
        W = int(2 * R / cell)
        top = np.full((W, W), -9.0)          # highest surface below 2.3 units over the floor
        up = np.full((W, W), -9.0)           # highest upward-facing surface below 2.3
        floor_y = None
        pts = []
        for i in range(len(tri)):
            a, b_, c = A[i], B[i], Cc[i]
            if max(abs(a[0] - cx), abs(b_[0] - cx), abs(c[0] - cx)) > R + 3 or max(abs(a[2] - cz), abs(b_[2] - cz), abs(c[2] - cz)) > R + 3:
                continue
            e = max(np.linalg.norm(b_ - a), np.linalg.norm(c - a), np.linalg.norm(c - b_))
            s = min(int(e / cell) + 1, 120)
            uu, vv = np.meshgrid(np.arange(s + 1), np.arange(s + 1))
            m = uu + vv <= s
            uu = uu[m] / s; vv = vv[m] / s
            p = a + np.outer(uu, b_ - a) + np.outer(vv, c - a)
            pts.append((p, ny[i]))
        allp = np.concatenate([p for p, _ in pts]); allu = np.concatenate([np.full(len(p), u) for p, u in pts])
        # the kitchen floor: the most common upward height under the station row's area
        near = (np.abs(allp[:, 0] - cx) < 4) & (np.abs(allp[:, 2] - cz) < 4) & (allu > 0.9)
        hy = np.round(allp[near, 1], 1)
        vals, cnt = np.unique(hy, return_counts=True)
        floor_y = float(vals[np.argmax(cnt * (vals < 0.4))]) if len(vals) else 0.0
        ok = (allp[:, 1] > floor_y - 0.3) & (allp[:, 1] < floor_y + 2.3)
        gi = ((allp[:, 0] - cx + R) / cell).astype(int); gj = ((allp[:, 2] - cz + R) / cell).astype(int)
        inb = ok & (gi >= 0) & (gj >= 0) & (gi < W) & (gj < W)
        np.maximum.at(top, (gj[inb], gi[inb]), allp[inb, 1] - floor_y)
        upm = inb & (allu > 0.85)
        np.maximum.at(up, (gj[upm], gi[upm]), allp[upm, 1] - floor_y)
        # picture: height colours, stations in red, the dump's lobby spawn ignored
        img = np.zeros((W, W, 3), np.uint8)
        h = top
        img[h <= -8] = (0, 0, 0)
        fl = (h > -8) & (h < 0.12)
        img[fl] = (70, 110, 70)                         # floor (free)
        lo = (h >= 0.12) & (h < 0.6)
        img[lo] = (200, 170, 60)                        # low (step, chair seats)
        mid = (h >= 0.6) & (h < 1.2)
        img[mid] = (70, 120, 220)                       # counter height
        hi = h >= 1.2
        img[hi] = (220, 220, 220)                       # tall (walls, hoods, shelves)
        im = Image.fromarray(img[::-1]).resize((W * 2, W * 2), Image.NEAREST)
        dr = ImageDraw.Draw(im)
        def px(x, z):
            return ((x - cx + R) / cell * 2, (W - (z - cz + R) / cell) * 2)
        for nme, x, y, z in st:
            X, Y = px(x, z)
            dr.ellipse((X - 4, Y - 4, X + 4, Y + 4), outline=(255, 0, 0), width=2)
        for nme, x, y, z in nodes:
            if 'floor' in nme.lower() or 'trash' in nme.lower() or 'oven' in nme.lower():
                X, Y = px(x, z)
                dr.text((X + 3, Y), nme[:18], fill=(255, 255, 0))
        # 1 unit grid ticks
        for t in range(-int(R), int(R) + 1):
            X, _ = px(cx + t, cz); _, Y = px(cx, cz + t)
            dr.line((X, W * 2 - 6, X, W * 2), fill=(255, 255, 255))
            dr.line((0, Y, 6, Y), fill=(255, 255, 255))
        im.save(os.path.join(out, '%s.png' % pkg))
        # surface heights at each station and the chef's side
        lines = []
        for nme, x, y, z in sorted(st, key=lambda q: q[1]):
            i = int((x - cx + R) / cell); j = int((z - cz + R) / cell)
            u = up[max(j - 3, 0):j + 4, max(i - 3, 0):i + 4]
            lines.append('%s y%.2f surface %.2f' % (nme, y - floor_y, float(u.max())))
        # the row's direction and the free floor each side of it (distance to the first non-floor, per station)
        ang = math.atan2(sz.max() - sz.min(), sx.max() - sx.min())
        side_free = {}
        for sgn, name in ((1, '+z side'), (-1, '-z side')):
            ds = []
            for nme, x, y, z in st:
                d = 0.0
                # step off the row until free floor, then measure how far the free floor goes
                start = None
                for t in np.arange(0.1, 6, 0.05):
                    X = x - math.sin(ang) * t * sgn; Z = z + math.cos(ang) * t * sgn
                    i = int((X - cx + R) / cell); j = int((Z - cz + R) / cell)
                    if not (0 <= i < W and 0 <= j < W):
                        break
                    free = -8 < top[j, i] < 0.12
                    if start is None and free:
                        start = t
                    if start is not None and not free:
                        d = t - start
                        break
                else:
                    d = (6 - start) if start is not None else 0
                ds.append((round(start, 2) if start is not None else None, round(d, 2)))
            side_free[name] = ds
        hist = np.round(up[up > 0.2], 1)
        hv, hc = np.unique(hist, return_counts=True)
        common = sorted(zip(hc, hv), reverse=True)[:6]
        report.append('%s: floor %.2f, row x %.1f..%.1f z %.1f..%.1f; stations: %s; free floor (counter edge, depth) %s; common surface heights %s' % (
            pkg, floor_y, sx.min(), sx.max(), sz.min(), sz.max(), '; '.join(lines), side_free,
            ', '.join('%.1f(%d)' % (h_, c_) for c_, h_ in common)))
    open(os.path.join(out, 'report.txt'), 'w').write('\n'.join(report) + '\n')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
