# -*- coding: utf-8 -*-
"""实体提取全量对名 2026-12-20。方法同试点 entity_table_pilot_20261220.py
(ezdxf query TEXT/MTEXT + 插入点框选 + 表头列位归位, LISP/VBA 同构)。
全量: 全部节点表 + 总回路表, 导线名精确对比, 不合并不同名。"""
import json, re
from collections import Counter, defaultdict
from pathlib import Path
import ezdxf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa/tilewise_pilot_20261216"
NODE_HDR = ['Cav ID', 'Wire ID', 'Color', 'Size', 'Material', 'Option',
            'Terminal', 'Seal', 'Multicore ID']
MASTER_HDR = ['Wire ID', 'Color', 'Size / Gauge', 'Length', 'From', 'Pin',
              'Loc', 'To', 'Pin', 'Loc', 'Terminal 1', 'Seal 1',
              'Terminal 2', 'Seal 2']

def clean(t):
    t = re.sub(r'\\[A-Za-z][^;]*;', '', t)
    t = t.replace('\\o\\l', '').replace('\\o', '').replace('\\l', '')
    return t.replace('{', '').replace('}', '').replace('\\P', ' ').strip()

doc = ezdxf.readfile(str(ROOT / "input/unpacked/yibiao.dxf"))
texts = []
for e in doc.modelspace().query('TEXT MTEXT'):
    t = clean(e.dxf.text if e.dxftype() == 'TEXT' else e.plain_text())
    if t:
        texts.append((e.dxf.insert.x, e.dxf.insert.y, t))
print('text entities:', len(texts))

def row_cells(cols_x, cy, x_lo, x_hi, y_tol):
    cells = [''] * len(cols_x)
    for x, y, t in texts:
        if x_lo < x < x_hi and abs(y - cy) < y_tol:
            c = min(range(len(cols_x)), key=lambda i: abs(cols_x[i] - x))
            if abs(cols_x[c] - x) < 9:
                cells[c] = (cells[c] + ' ' + t).strip() if cells[c] else t
    return cells

# 总回路表
heads = sorted((x, y) for x, y, t in texts
               if t == 'Wire ID' and x > 28500 and 900 < y < 940)
master = []
for bi, (hx, hy) in enumerate(heads):
    hdr = sorted((x, t) for x, y, t in texts
                 if abs(y - hy) < 2.5 and hx - 5 < x < hx + 200)
    assert [t for _, t in hdr] == MASTER_HDR, hdr
    cols = [x for x, _ in hdr]
    r = 1
    while True:
        cells = row_cells(cols, hy - 5.0 * r, hx - 5, hx + 200, 2.5)
        if not cells[0]:
            break
        master.append(dict(zip(
            ['wire', 'color', 'size', 'length', 'from', 'from_pin', 'from_loc',
             'to', 'to_pin', 'to_loc', 'term1', 'seal1', 'term2', 'seal2'],
            cells), block=bi, row=r))
        r += 1
print('master rows:', len(master))

# 节点表全量
groups = []
for x, y, t in texts:
    if t == 'Cav ID' and x < 28500:
        hdr = sorted((xx, tt) for xx, yy, tt in texts
                     if abs(yy - y) < 1.5 and x - 2 < xx < x + 100)
        if [tt for _, tt in hdr] == NODE_HDR:
            groups.append((x, y, [xx for xx, _ in hdr]))
groups.sort(key=lambda g: (round(g[1], 1), g[0]))
tables = []
for g in groups:
    if tables and abs(g[1] - tables[-1][0][1]) < 1.5 and \
            g[0] - tables[-1][-1][0] < 130:
        tables[-1].append(g)
    else:
        tables.append([g])
print('node tables:', len(tables), 'groups:', sum(len(t) for t in tables))

def table_title(tab):
    x_lo, x_hi, y = tab[0][0] - 10, tab[-1][0] + 110, tab[0][1]
    cands = [(x, t) for x, yy, t in texts
             if y + 2 < yy < y + 20 and x_lo < x < x_hi
             and re.fullmatch(r'IP[S0-9][A-Za-z0-9\-]*', t)]
    if cands:
        return sorted(cands)[-1][1]
    # 放宽: 上方30内任意 IP 名 / G- 接地名
    cands = [(x, t) for x, yy, t in texts
             if y + 2 < yy < y + 32 and x_lo - 20 < x < x_hi + 20
             and re.fullmatch(r'(IP[S0-9][A-Za-z0-9\-]*|G-[A-Za-z0-9\-_]+)', t)]
    return sorted(cands)[-1][1] if cands else None

all_rows = []
untitled = 0
for ti, tab in enumerate(tables):
    name = table_title(tab) or f'UNTITLED#{ti}'
    if name.startswith('UNTITLED'):
        untitled += 1
    r, empty = 1, 0
    while r <= 80:
        cy = tab[0][1] - 4.25 * r
        got = [row_cells(cols, cy, gx - 6, gx + 102, 2.0)
               for gx, gy, cols in tab]
        if all(not c[0] and not c[1] for c in got):
            empty += 1
            if empty >= 2:
                break
        else:
            empty = 0
            for gi, cells in enumerate(got):
                if cells[0] or cells[1]:
                    all_rows.append(dict(zip(
                        ['cav', 'wire', 'color', 'size', 'material',
                         'option', 'terminal', 'seal', 'multicore'], cells),
                        table=name, group=gi, row=r))
        r += 1
print('untitled tables:', untitled, 'node rows:', len(all_rows))

master_names = [m['wire'] for m in master]
node_names = [r['wire'] for r in all_rows if r['wire']]
ms, ns = set(master_names), set(node_names)
both = ms & ns
only_m = sorted(ms - ns)
only_n = sorted(ns - ms)
print(f"master rows {len(master_names)} unique {len(ms)}")
print(f"node rows-with-wire {len(node_names)} unique {len(ns)}")
print(f"exact match unique {len(both)}")
print(f"only master {len(only_m)} only node {len(only_n)}")
# 行级: 节点行名在总表 / 总表行名在节点表
print('node rows name-in-master:', sum(1 for w in node_names if w in ms),
      '/', len(node_names))
print('master rows name-in-node:', sum(1 for w in master_names if w in ns),
      '/', len(master_names))

res = {'master_rows': len(master), 'master_unique': len(ms),
       'node_tables': len(tables), 'untitled_tables': untitled,
       'node_rows': len(all_rows), 'node_rows_with_wire': len(node_names),
       'node_unique': len(ns), 'exact_match_unique': len(both),
       'exact_match_names': sorted(both),
       'only_master': only_m, 'only_node': only_n,
       'node_rows_in_master': sum(1 for w in node_names if w in ms),
       'master_rows_in_node': sum(1 for w in master_names if w in ns),
       'all_node_rows': all_rows, 'master': master}
(OUT / 'entity_full_compare_20261220.json').write_text(
    json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
print('saved')
