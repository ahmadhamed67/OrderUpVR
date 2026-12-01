"""Every UI element the game's scripts create (MenuNewElement and friends), from the decompiled scripts.

    python tools/re/ui_catalog.py <decompiled src folder> <out.json>

For each element: its name (or name prefix when the script builds it from a counter), parent, type, image, the script
and function that create it. Read with ui_roles.py, which gives each one its place in VR.
"""
import json
import os
import re
import sys

CALL = re.compile(r'(\w+):(MenuNewElement|MenuNewMenu|NewElement|CreateElement)\(\{')


def balanced(text, i):
    """text[i] == '{': return the index after the matching '}'"""
    depth = 0
    j = i
    in_str = False
    while j < len(text):
        ch = text[j]
        if in_str:
            if ch == '\\':
                j += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in '{[(':
            depth += 1
        elif ch in '}])':
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return len(text)


def top_fields(body):
    """the top-level 'key = value' fields of a struct literal body (without the outer braces)"""
    out = {}
    depth = 0
    start = 0
    in_str = False
    parts = []
    for j, ch in enumerate(body):
        if in_str:
            if ch == '"' and body[j - 1] != '\\':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in '{[(':
            depth += 1
        elif ch in '}])':
            depth -= 1
        elif ch == ',' and depth == 0:
            parts.append(body[start:j])
            start = j + 1
    parts.append(body[start:])
    for p in parts:
        p = p.strip()
        m = re.match(r'(\w+)\s*=\s*(.*)$', p, re.S)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def func_at(text, pos):
    i = text.rfind('\nfunction ', 0, pos)
    if i < 0:
        return '<module>'
    return text[i + 10:text.index('(', i)].strip()


def name_of(v):
    v = v.strip()
    if re.fullmatch(r'\w+', v):
        return v, None
    m = re.fullmatch(r'\((\w+) \+ (.+)\)', v)
    if m:
        return m.group(1), 'prefix'
    m = re.fullmatch(r'"([^"]*)"', v)
    if m:
        return m.group(1), None
    return v, 'expr'


def add_children(rows, script, func, parent, text):
    """nested children = [{name = ..., ...}, ...] of an element: each one with its parent"""
    text = text.strip()
    if not text.startswith('['):
        return
    i = 1
    while True:
        i = text.find('{', i)
        if i < 0:
            return
        j = balanced(text, i)
        fields = top_fields(text[i + 1:j - 1])
        nm, kind = name_of(fields['name']) if 'name' in fields else (None, None)
        if nm:
            rows.append({'script': script, 'func': func, 'name': nm, 'name_kind': kind, 'parent': parent,
                         'parent_kind': None, 'type': fields.get('type', '').strip(),
                         'image': fields.get('image', fields.get('bg_image', '')).strip().strip('"'),
                         'pos': fields.get('pos', ''), 'just': fields.get('just', ''), 'dims': fields.get('dims', ''),
                         'focusable': fields.get('focusable', ''), 'events': 'events' in fields, 'nested': True})
        add_children(rows, script, func, nm or parent, fields.get('children', ''))
        i = j


def main():
    src, out = sys.argv[1], sys.argv[2]
    rows = []
    for f in sorted(os.listdir(src)):
        if not f.endswith('.c'):
            continue
        text = open(os.path.join(src, f), encoding='utf-8').read()
        for m in CALL.finditer(text):
            i = m.end() - 1
            j = balanced(text, i)
            fields = top_fields(text[i + 1:j - 1])
            if 'name' not in fields:
                continue
            nm, kind = name_of(fields['name'])
            par = fields.get('parent')
            pn, pk = name_of(par) if par else (None, None)
            add_children(rows, f[:-2], func_at(text, m.start()), nm, fields.get('children', ''))
            rows.append({
                'script': f[:-2], 'func': func_at(text, m.start()), 'name': nm, 'name_kind': kind,
                'parent': pn, 'parent_kind': pk, 'type': fields.get('type', '').strip(),
                'image': fields.get('image', fields.get('bg_image', '')).strip().strip('"'),
                'pos': fields.get('pos', ''), 'just': fields.get('just', ''), 'dims': fields.get('dims', ''),
                'focusable': fields.get('focusable', ''), 'events': 'events' in fields,
            })
    json.dump(rows, open(out, 'w'), indent=1)
    print(len(rows), 'elements from', len(set(r['script'] for r in rows)), 'scripts;',
          sum(1 for r in rows if r['name_kind'] == 'expr'), 'computed names')


if __name__ == '__main__':
    main()
