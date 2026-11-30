"""Order Up VR: read a tester's view recording (what their headset showed, from ouvr_view.exe).

    python tools/ViewRec.py <part.bin | folder of parts> <out folder> [--every N] [--sheet 4x3]

Writes every Nth picture as <out>/<hh-mm-ss.mmm>_<n>.jpg (local time of the tester's PC is not known: UTC) and contact
sheets <out>/sheet_NNN.jpg (a grid of pictures with their times), and prints the time range and picture count.
"""
import datetime
import glob
import io
import os
import struct
import sys


def frames(path):
    with open(path, 'rb') as f:
        if f.read(8) != b'OUVRVID1':
            raise SystemExit(f'{path}: not a view recording')
        while True:
            h = f.read(20)
            if len(h) < 20:
                return
            t, w, hh, n = struct.unpack('<dIII', h)
            data = f.read(n)
            if len(data) < n:
                return
            yield t, w, hh, data


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 1
    grid = sys.argv[sys.argv.index('--sheet') + 1] if '--sheet' in sys.argv else '4x3'
    if '--every' in sys.argv:
        args.remove(str(every))
    if '--sheet' in sys.argv:
        args.remove(grid)
    src, out = args[0], args[1]
    parts = sorted(glob.glob(os.path.join(src, '*.bin'))) if os.path.isdir(src) else [src]
    os.makedirs(out, exist_ok=True)
    allf = []
    for p in parts:
        allf.extend(frames(p))
    allf.sort(key=lambda x: x[0])
    picked = allf[::every]
    names = []
    for i, (t, w, h, data) in enumerate(picked):
        ts = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime('%H-%M-%S.%f')[:-3]
        name = os.path.join(out, f'{ts}_{i:05d}.jpg')
        with open(name, 'wb') as f:
            f.write(data)
        names.append((ts, data))
    if allf:
        a = datetime.datetime.fromtimestamp(allf[0][0], datetime.timezone.utc)
        b = datetime.datetime.fromtimestamp(allf[-1][0], datetime.timezone.utc)
        print(f'{len(allf)} pictures {a:%H:%M:%S} - {b:%H:%M:%S} UTC ({(b - a).total_seconds():.0f} s), {allf[0][1]}x{allf[0][2]}; wrote {len(picked)}')
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    cols, rows = (int(x) for x in grid.split('x'))
    per = cols * rows
    for s in range(0, len(names), per):
        chunk = names[s:s + per]
        ims = [Image.open(io.BytesIO(d)).convert('RGB') for _, d in chunk]
        tw = 320
        th = int(ims[0].height * tw / ims[0].width)
        sheet = Image.new('RGB', (cols * tw, rows * (th + 16)), (20, 20, 20))
        dr = ImageDraw.Draw(sheet)
        for k, (im, (ts, _)) in enumerate(zip(ims, chunk)):
            x, y = (k % cols) * tw, (k // cols) * (th + 16)
            sheet.paste(im.resize((tw, th)), (x, y + 16))
            dr.text((x + 4, y + 2), ts.replace('-', ':'), fill=(255, 255, 0))
        sheet.save(os.path.join(out, f'sheet_{s // per:03d}.jpg'), quality=80)


if __name__ == '__main__':
    main()
