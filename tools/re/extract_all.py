"""Walk Chef.wad (nested '0DAW' WADs) and write every file to <out>/raw/<pkg>/<hash>.<kind>; scripts (MLSC) also to
<out>/scripts/. Prints a census by kind. Game data stays in the research folder (never committed or shipped)."""
import os, struct, sys, zlib, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from order_up_wad import CHEF, parse

out = sys.argv[1] if len(sys.argv) > 1 else r'C:/ClaudeProject/OrderUpVR-research'
census = collections.Counter()
nscripts = 0

def kind(b):
    if b[:4] == b'0DAW': return 'wad'
    if b'MLSC' in b[:64] or b'FITG' in b[:64]: return 'csl'
    if b[:4] in (b'DDS ',): return 'dds'
    return 'bin'

def walk(buf, path, depth):
    global nscripts
    try:
        hdr, table, locs = parse(buf)
    except Exception:
        return False
    n, tsize, a, comp, usize, csize = hdr
    body = buf
    base = 0
    if comp:
        try:
            body = zlib.decompress(buf[tsize:]); base = -1
        except Exception:
            body = buf
    for h, (off, size) in table.items():
        b = body[off:off + size] if base == -1 else buf[off:off + size]
        k = kind(b)
        if k == 'wad' and walk(b, path + ['%08x' % h], depth + 1):
            census['wad'] += 1
            continue
        census[k] += 1
        if k == 'csl':
            nscripts += 1
            open(os.path.join(out, 'scripts', '_'.join(path + ['%08x' % h]) + '.csl'), 'wb').write(b)
    return True

data = open(CHEF, 'rb').read()
walk(data, ['chef'], 0)
print(dict(census), 'scripts', nscripts)
