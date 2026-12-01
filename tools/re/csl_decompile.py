"""Order Up!! script decompiler: CSL V0.9.1 images (FITG/MLSC) -> readable C-like source.

    python tools/re/csl_decompile.py <scripts folder> <out folder>

The bytecode layout and every opcode's operands come from the game's own CSL disassembler in the EBOOT (0x2deb5c) and
its opcode tables (0x33d95c, 0x33e388); see csl_ops.py. The output is for reading only (game logic, names, UI layouts):
it stays in the research folder and is never shipped.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from csl_file import Image  # noqa: E402
from csl_ops import decode  # noqa: E402

REF_KIND = {0: 'member', 1: 'key', 2: 'value', 3: 'module', 4: 'local', 5: 'param', 6: 'self'}
BIN = {'sub': '-', 'div': '/', 'mul': '*', 'mod': '%', 'lshift': '<<', 'rshift': '>>', 'band': '&', 'bor': '|',
       'bxor': '^', 'add': '+', 'add_i': '+', 'add_r': '+', 'add_ri': '+', 'add_p': '+', 'add_pi': '+', 'add_pr': '+',
       'add_pri': '+', 'cmp_e': '==', 'cmp_ne': '!=', 'cmp_lt': '<', 'cmp_lte': '<=', 'cmp_gt': '>', 'cmp_gte': '>=',
       'and': '&&', 'or': '||', 'concat': '..'}
ASSIGN_OP = {'sub': '-=', 'div': '/=', 'mul': '*=', 'mod': '%=', 'lshift': '<<=', 'rshift': '>>=', 'band': '&=',
             'bor': '|=', 'bxor': '^=', 'add': '+='}
PROP = {0: 'type', 1: 'boolean', 2: 'crc', 3: 'string', 4: 'number', 5: 'integer', 6: 'ident'}


class E:
    """an expression on the simulated stack"""
    __slots__ = ('t', 'kind', 'val', 'items', 'obj', 'call')

    def __init__(self, t, kind='expr', val=None):
        self.t, self.kind, self.val, self.items, self.obj, self.call = t, kind, val, None, None, False

    def __str__(self):
        return self.t


def lit_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'


class Func:
    def __init__(self, im, idx, at):
        self.im, self.idx, self.at = im, idx, at
        w = im.w
        self.name_ident = w(at + 4)
        self.nlocals = w(at + 0x20)
        s = w(at + 0x30)
        n = w(at + 0x30 + s)
        self.code = im.b[at + 0x34 + s: at + 0x34 + s + n]
        self.ins = list(decode(self.code))
        self.name = None
        self.locals = {}
        self.params = set()


class Decompiler:
    def __init__(self, im):
        self.im = im
        self.funcs = [Func(im, i, a) for i, a in enumerate(im.func_at)]
        self.d32 = self._pool(im.d32_at, 4)
        self.d64 = self._pool(im.d64_at, 8)
        self.children = {}   # func index -> name

    def _pool(self, at, size):
        n = self.im.w(at)
        if n < 0 or n > 100000:
            return []
        return [self.im.b[at + 4 + size * i: at + 4 + size * (i + 1)] for i in range(n)]

    def ident(self, i):
        return self.im.idents[i] if 0 <= i < len(self.im.idents) else 'ident_%d' % i

    def num(self, bits):
        f = struct.unpack('>f', struct.pack('>I', bits & 0xffffffff))[0]
        r = repr(round(f, 6))
        return r[:-2] if r.endswith('.0') and False else r

    # ------------------------------------------------------------------ expressions -> statements
    def run(self, fn):
        im = self.im
        st = []
        out = []        # (pc, kind, text, target)  kind: stmt | cbr (branch if false) | ctr (branch if true) | br | label
        pend_sc = {}    # pc -> list of (op, left) short-circuit merges
        pend_tern = {}  # pc -> (cond)
        cond_at = {}    # target -> index in out of a pending cbr (for ternary detection)
        slot = None
        loopvars = {}

        def lname(i):
            return fn.locals.get(i, 'local%d' % i)

        def pop():
            return st.pop() if st else E('<?>')

        def emit(pc, t, kind='stmt', target=None):
            out.append([pc, kind, t, target])

        for k, (pc, op, v, x, nx) in enumerate(fn.ins):
            # merges at this pc
            if pc in pend_tern:
                for cond, a in pend_tern.pop(pc):
                    b = pop()
                    st.append(E('(%s ? %s : %s)' % (cond, a, b)))
            if pc in pend_sc:
                for sop, left in reversed(pend_sc.pop(pc)):
                    right = pop()
                    st.append(E('(%s %s %s)' % (left, sop, right)))
            if op == 'break':
                continue
            if op == 'push_nil': st.append(E('nil', 'lit'))
            elif op == 'push_false': st.append(E('false', 'lit'))
            elif op == 'push_true': st.append(E('true', 'lit'))
            elif op == 'push_int': st.append(E(str(v), 'int', v))
            elif op == 'push_int_i':
                val = struct.unpack('<i', self.d32[v])[0] if 0 <= v < len(self.d32) else None
                st.append(E(str(val) if val is not None else 'd32[%d]' % v, 'int', val))
            elif op == 'push_num': st.append(E(self.num(v), 'num'))
            elif op == 'push_num_i':
                val = struct.unpack('<f', self.d32[v])[0] if 0 <= v < len(self.d32) else None
                st.append(E(repr(round(val, 6)) if val is not None else 'd32f[%d]' % v, 'num'))
            elif op == 'push_enum': st.append(E('enum(%d)' % v, 'int', v))
            elif op == 'push_enum_i':
                val = struct.unpack('<i', self.d32[v])[0] if 0 <= v < len(self.d32) else v
                st.append(E('enum(0x%x)' % (val & 0xffffffff), 'int', val))
            elif op == 'push_str': st.append(E(lit_str(im.strings[v]) if 0 <= v < len(im.strings) else 'str_%d' % v, 'str'))
            elif op == 'push_ident': st.append(E(self.ident(v), 'ident', self.ident(v)))
            elif op == 'push_data': st.append(E(self.ident(v), 'global', self.ident(v)))
            elif op == 'push_local': st.append(E(lname(x), 'local', x))
            elif op == 'push_param':
                fn.params.add(x)
                st.append(E('arg%d' % x, 'param', x))
            elif op == 'push_self': st.append(E('self', 'self'))
            elif op == 'push_module': st.append(E('module', 'module'))
            elif op == 'push_child_func':
                st.append(E('function_%d' % v, 'func', v))
            elif op in ('new_struct', 'new_table', 'new_array'):
                pop()
                e = E('', op); e.items = []
                st.append(e)
            elif op == 'init_array':
                val = pop(); pop()
                a = st[-1] if st else E('[]', 'new_array')
                if a.items is None: a.items = []
                a.items.append((None, val))
                st.append(E('<idx>', 'idx'))
            elif op == 'add_entry':
                val = pop(); key = pop()
                s = st[-1] if st else E('{}', 'new_struct')
                if s.items is None: s.items = []
                s.items.append((key, val))
            elif op in ('dot', 'dot_p'):
                o = pop(); st.append(E('%s.%s' % (o, self.ident(v))))
            elif op in ('dot_s', 'dot_sp'):
                o = pop()
                m = E('%s.%s' % (o, self.ident(v)), 'method'); m.obj = o; m.val = self.ident(v)
                st.append(m); st.append(E('<self>', 'selfarg'))
            elif op in ('call', 'call_p'):
                argc = pop()
                n = argc.val if argc.kind == 'int' and isinstance(argc.val, int) else 0
                args = [pop() for _ in range(n)][::-1]
                o = pop(); f = pop()
                if f.kind == 'method':
                    t = '%s:%s(%s)' % (f.obj, f.val, ', '.join(self.fmt(a) for a in args))
                else:
                    t = '%s(%s)' % (f, ', '.join(self.fmt(a) for a in args))
                if op == 'call':
                    emit(pc, t)
                else:
                    e = E(t, 'call'); e.call = True; st.append(e)
            elif op == 'drop':
                e = pop()
                if e.call: emit(pc, e.t)
                elif e.kind not in ('idx', 'lit', 'int', 'str', 'ident', 'local', 'param', 'global', 'num'):
                    if e.kind in ('new_array', 'new_struct', 'new_table'):
                        pass
                    else:
                        emit(pc, '%s;' % self.fmt(e) if False else self.fmt(e))
            elif op == 'dup':
                e = st[-1] if st else E('<?>')
                st.append(e)
            elif op in BIN:
                b = pop(); a = pop(); st.append(E('(%s %s %s)' % (self.fmt(a), BIN[op], self.fmt(b))))
            elif op == 'not': st.append(E('!%s' % self.fmt(pop())))
            elif op == 'neg': st.append(E('-%s' % self.fmt(pop())))
            elif op == 'bnot': st.append(E('~%s' % self.fmt(pop())))
            elif op == 'test': st.append(E('test(%s)' % self.fmt(pop())))
            elif op == 'get_prop': st.append(E('%s.%s' % (self.fmt(pop()), PROP.get(x, 'prop%d' % x))))
            elif op == 'make_const': st.append(E('const(%s)' % self.fmt(pop())))
            elif op == 'make_weak': st.append(E('weak(%s)' % self.fmt(pop())))
            elif op == 'import': st.append(E('import(%s)' % self.fmt(pop()), 'import'))
            elif op == 'sleep': emit(pc, 'sleep(%s)' % self.fmt(pop()))
            elif op == 'bind': emit(pc, 'bind(%s)' % self.fmt(pop()))
            elif op == 'return':
                e = pop()
                emit(pc, 'return' if e.t == 'nil' and k == len(fn.ins) - 1 else 'return %s' % self.fmt(e), 'ret')
            elif op == 'init_local':
                fn.locals[x] = self.ident(v) if v else 'tmp%d' % x
            elif op == 'init_local_func':
                fn.locals[x] = self.ident(v)
            elif op == 'local_slot':
                slot = (lname(x), pop())
            elif op == 'param_slot':
                slot = ('arg%d' % x, pop())
            elif op == 'declare':
                if x & 2:
                    slot = ('global ' + self.ident(v), pop())
                else:
                    emit(pc, 'global %s' % self.ident(v))
                    slot = None
            elif op == 'declare_class':
                base = pop()
                st.append(E('class %s%s' % (self.ident(v), '' if base.t == 'nil' else ' : %s' % base), 'class'))
            elif op == 'load_slot':
                val = pop(); ri = pop(); rv = pop()
                info = ri.val if ri.kind == 'int' and isinstance(ri.val, int) else 0
                slot = (self.refexpr(info, rv, st, fn), val)
            elif op == 'ref':
                rv = pop()
                st.append(E(self.refexpr(x, rv, st, fn, test=True)))
            elif op in ('assign', 'assign_p', 'assign_c') or op.endswith('_a') or op.endswith('_pa'):
                tgt, val = slot if slot else ('<slot>', pop())
                slot = None
                base = op[:-2] if op.endswith('_a') and op not in ('assign_p',) else op[:-3] if op.endswith('_pa') else None
                if op.startswith('add_') and op not in ('add_a', 'add_pa'):
                    base = 'add'
                aop = ASSIGN_OP.get(base, '=') if base else '='
                if tgt.startswith('global ') and val.kind == 'func':
                    self.children[val.val] = tgt[7:]
                    emit(pc, '<func %d %s>' % (val.val, tgt[7:]), 'func')
                    continue
                if val.kind == 'func':
                    self.children[val.val] = tgt
                    emit(pc, '<func %d %s>' % (val.val, tgt), 'func')
                    continue
                t = '%s%s %s %s' % ('const ' if op == 'assign_c' else '', tgt, aop, self.fmt(val))
                if op in ('assign_p',) or op.endswith('_pa'):
                    st.append(E('(%s)' % t))
                else:
                    emit(pc, t)
            elif op in ('bfa', 'btr'):
                c = pop()
                tgt = nx + v
                emit(pc, self.fmt(c), 'cbr' if op == 'bfa' else 'ctr', tgt)
                cond_at.setdefault(tgt, []).append((len(out) - 1, len(st), op))
            elif op in ('bbfa', 'bbtr'):
                left = pop()
                pend_sc.setdefault(nx + v, []).append(('&&' if op == 'bbfa' else '||', self.fmt(left)))
            elif op == 'bra':
                tgt = nx + v
                # expression-level conditional (a ? b : c): the branch over the else value leaves one more item
                handled = False
                if nx in cond_at:
                    for (oi, depth, cop) in cond_at[nx]:
                        if len(st) == depth + 1 and out[oi][1] in ('cbr', 'ctr') and tgt > nx:
                            cond = out[oi][2] if cop == 'bfa' else '!' + out[oi][2]
                            out[oi][1] = 'dead'
                            pend_tern.setdefault(tgt, []).append((cond, self.fmt(pop())))
                            handled = True
                            break
                if not handled:
                    emit(pc, '', 'br', tgt)
            elif op == 'bnref':
                emit(pc, 'bnref', 'cbr', nx + v)
            elif op == 'for_start':
                step = pop(); end = pop(); start = pop()
                emit(pc, '%s = %s; %s; %s' % (lname(x), self.fmt(start), self.fmt(end), self.fmt(step)), 'for', nx + v)
            elif op == 'for_next':
                emit(pc, lname(x), 'fornext', nx + v)
            elif op == 'foreach_start':
                coll = pop()
                emit(pc, self.fmt(coll), 'foreach', nx + v)
                loopvars[pc] = x
            elif op == 'foreach_next':
                emit(pc, str(x), 'foreachnext', nx + v)
            elif op == 'end_locals':
                pass
            else:
                emit(pc, '/* %s %s %s */' % (op, '' if v is None else v, '' if x is None else x))
        for t, lst in pend_tern.items():
            pass
        return out

    def refexpr(self, info, rv, st, fn, test=False):
        kind = REF_KIND.get(info & 7, 'k%d' % (info & 7))
        name = rv.val if rv.kind == 'ident' else None
        if kind == 'member':
            rs = st.pop() if st else E('<?>')
            e = '%s.%s' % (rs, name) if name else '%s[%s]' % (rs, self.fmt(rv))
        elif kind in ('key', 'value'):
            rs = st.pop() if st else E('<?>')
            e = '%s[%s]' % (rs, self.fmt(rv))
        elif kind == 'module':
            e = name or 'module[%s]' % self.fmt(rv)
        elif kind == 'local':
            i = rv.val if rv.kind == 'int' else None
            e = fn.locals.get(i, 'local%s' % i) if i is not None else 'local[%s]' % rv
        elif kind == 'param':
            e = 'arg%s' % (rv.val if rv.kind == 'int' else rv)
        elif kind == 'self':
            e = 'self.%s' % (name or rv)
        else:
            e = '%s<%s>' % (kind, rv)
        if test and info & 0x40:
            return 'exists(%s)' % e
        return e

    def fmt(self, e, ind=''):
        if e.kind in ('new_struct', 'new_table'):
            items = e.items or []
            if not items:
                return '{}'
            parts = []
            for k, v in items:
                ks = k.val if k.kind == 'ident' else '[%s]' % self.fmt(k)
                parts.append('%s = %s' % (ks, self.fmt(v, ind + '    ')))
            one = '{' + ', '.join(parts) + '}'
            if len(one) < 100:
                return one
            return '{\n' + ''.join('%s    %s,\n' % (ind, p) for p in parts) + ind + '}'
        if e.kind == 'new_array':
            items = e.items or []
            one = '[' + ', '.join(self.fmt(v, ind + '    ') for _, v in items) + ']'
            if len(one) < 100:
                return one
            return '[\n' + ''.join('%s    %s,\n' % (ind, self.fmt(v, ind + '    ')) for _, v in items) + ind + ']'
        return e.t

    # ------------------------------------------------------------------ structuring
    def structure(self, out, ind):
        lines = []
        targets = set()
        for s in out:
            if s[1] in ('cbr', 'ctr', 'br'):
                targets.add(s[3])
        pcs = [s[0] for s in out]

        def find(pc):
            for i, s in enumerate(out):
                if s[0] >= pc:
                    return i
            return len(out)

        def block(i, j, depth):
            res = []
            while i < j:
                pc, kind, t, tgt = out[i]
                pad = ind * depth
                if kind == 'dead':
                    i += 1; continue
                if kind in ('cbr', 'ctr') and tgt is not None and tgt > pc:
                    k = find(tgt)
                    cond = t if kind == 'cbr' else '!(%s)' % t
                    if k <= j:
                        # else part: last statement of the then-block is a forward br past tgt
                        last = k - 1
                        while last > i and out[last][1] == 'dead':
                            last -= 1
                        if last > i and out[last][1] == 'br' and out[last][3] > tgt and find(out[last][3]) <= j:
                            k2 = find(out[last][3])
                            res.append('%sif (%s) {' % (pad, cond))
                            res += block(i + 1, last, depth + 1)
                            res.append('%s} else {' % pad)
                            res += block(k, k2, depth + 1)
                            res.append('%s}' % pad)
                            i = k2
                            continue
                        # while loop: then-block ends with a br back to before this condition
                        if last > i and out[last][1] == 'br' and out[last][3] <= pc:
                            res.append('%swhile (%s) {' % (pad, cond))
                            res += block(i + 1, last, depth + 1)
                            res.append('%s}' % pad)
                            i = k
                            continue
                        res.append('%sif (%s) {' % (pad, cond))
                        res += block(i + 1, k, depth + 1)
                        res.append('%s}' % pad)
                        i = k
                        continue
                    res.append('%sif (%s) goto L_%04x' % (pad, cond, tgt))
                elif kind in ('for', 'foreach'):
                    k = find(tgt)
                    # the loop's next-instruction sits right before the end target
                    end = k - 1 if k - 1 > i and out[k - 1][1] in ('fornext', 'foreachnext') else k
                    if kind == 'for':
                        res.append('%sfor (%s) {' % (pad, t))
                    else:
                        res.append('%sforeach (%s) {' % (pad, t))
                    res += block(i + 1, end, depth + 1)
                    res.append('%s}' % pad)
                    i = k
                    continue
                elif kind == 'br':
                    if tgt is not None and tgt <= pc:
                        res.append('%scontinue /* L_%04x */' % (pad, tgt))
                    else:
                        res.append('%sgoto L_%04x' % (pad, tgt))
                elif kind in ('fornext', 'foreachnext'):
                    pass
                elif kind == 'func':
                    res.append('%s%s' % (pad, t))
                elif kind == 'ret':
                    if t:
                        res.append('%s%s' % (pad, t))
                else:
                    if pc in targets:
                        res.append('L_%04x:' % pc)
                    for ln in t.split('\n'):
                        res.append('%s%s' % (pad, ln))
                i += 1
            return res

        return block(0, len(out), 1)

    def render(self):
        im = self.im
        outs = [self.run(fn) for fn in self.funcs]
        text = ['// %s  (decompiled from the game\'s compiled script; idents %d, strings %d, functions %d)' %
                (im.path, len(im.idents), len(im.strings), len(self.funcs))]

        def emit_func(i, name, depth):
            fn = self.funcs[i]
            params = ', '.join('arg%d' % p for p in range(max(fn.params) + 1)) if fn.params else ''
            body = self.structure(outs[i], '    ')
            res = ['', 'function %s(%s) {' % (name, params)]
            for ln in body:
                s = ln.strip()
                if s.startswith('<func '):
                    _, n, nm = s[1:-1].split(' ', 2)
                    sub = emit_func(int(n), nm, depth + 1)
                    lead = ln[:len(ln) - len(ln.lstrip())]
                    res += [lead + x if x else x for x in sub]
                else:
                    res.append(ln)
            res.append('}')
            return res

        text += emit_func(0, '<module>', 0)
        for i in range(1, len(self.funcs)):
            if i in self.children:
                continue
            text += emit_func(i, self.ident(self.funcs[i].name_ident), 0)
        return '\n'.join(text) + '\n'


def main():
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(dst, exist_ok=True)
    ok = bad = 0
    names = {}
    for f in sorted(os.listdir(src)):
        if not f.endswith('.csl'):
            continue
        b = open(os.path.join(src, f), 'rb').read()
        i = b.find(b'FITG')
        if i < 0:
            continue
        b = b[i:]
        try:
            im = Image(b)
            d = Decompiler(im)
            txt = d.render()
        except Exception as e:  # noqa: BLE001
            bad += 1
            print('FAIL', f, repr(e)[:120])
            continue
        name = im.name.replace('/', '__')
        if name in names:
            name = name[:-4] + '_' + f[5:-4] + '.csl'
        names[name] = f
        open(os.path.join(dst, name.replace('.csl', '.c')), 'w', encoding='utf-8').write(txt)
        ok += 1
    print('decompiled', ok, 'failed', bad)


if __name__ == '__main__':
    main()
