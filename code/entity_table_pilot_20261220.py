# -*- coding: utf-8 -*-
"""节点回路表+总回路表 实体提取随机1表试点（2026-12-20 用户裁定执行）。

照现成做法，不现编：
- ezdxf 官方《Get Content From DXF Entities》: msp.query("TEXT MTEXT") 取
  dxf.text / MTEXT.plain_text() 与插入点 dxf.insert；
  《Tutorial for Entity Selection》: 框选判据用插入点落框内（文字包围盒不准）。
  https://ezdxf.mozman.at/docs/tasks/get_entity_content.html
  https://ezdxf.mozman.at/docs/tutorials/entity_selection.html
- LISP/VBA 框选提取成熟逻辑（Autodesk论坛/CADTutor/cadlisp 现成代码同构）:
  ssget '((0 . "text,mtext")) 只选框内文字；entget 组码1=内容、10=插入点；
  按 Y 容差分行、行内按 X 排序归列。空格无文字会串列是现成代码已知坑，
  本实现按用户要求补：格线/表头列位定列，空格自然留空。
- 中望/AutoCAD DATAEXTRACTION 同理：框选文字对象+坐标导出后按坐标还原行列。

试点范围：随机抽 1 个节点回路表（种子固定可复现），总回路表全量实体提取作对照
（411 行参照集），对比导线名/端点/腔号，Option 先行（总表不收的配置不算错）。
不全量提取节点表。视觉识别不参与，只可事后校核。
"""
import json, random, re
from pathlib import Path
import ezdxf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa/tilewise_pilot_20261216"
DXF = ROOT / "input/unpacked/yibiao.dxf"
SEED = 202612200848

NODE_HDR = ['Cav ID', 'Wire ID', 'Color', 'Size', 'Material', 'Option',
            'Terminal', 'Seal', 'Multicore ID']
MASTER_HDR = ['Wire ID', 'Color', 'Size / Gauge', 'Length', 'From', 'Pin',
              'Loc', 'To', 'Pin', 'Loc', 'Terminal 1', 'Seal 1',
              'Terminal 2', 'Seal 2']

def clean(t):
    # MTEXT 格式码清理（ezdxf plain_text 已去大半，余下 \W..; \C..; 等）
    t = re.sub(r'\\[A-Za-z][^;]*;', '', t)
    t = t.replace('\\o\\l', '').replace('\\o', '').replace('\\l', '')
    return t.replace('{', '').replace('}', '').replace('\\P', ' ').strip()

doc = ezdxf.readfile(str(DXF))
texts = []  # (x, y, text) 插入点+内容，LISP 组码10/1 等价
for e in doc.modelspace().query('TEXT MTEXT'):
    t = clean(e.dxf.text if e.dxftype() == 'TEXT' else e.plain_text())
    if t:
        texts.append((e.dxf.insert.x, e.dxf.insert.y, t))
print('text entities:', len(texts))

def row_cells(cols_x, cy, x_lo, x_hi, y_tol):
    """一行内文字按最近列位归位（格线/表头定列，空格留空不串列）。"""
    cells = [''] * len(cols_x)
    for x, y, t in texts:
        if x_lo < x < x_hi and abs(y - cy) < y_tol:
            c = min(range(len(cols_x)), key=lambda i: abs(cols_x[i] - x))
            if abs(cols_x[c] - x) < 9:
                cells[c] = (cells[c] + ' ' + t).strip() if cells[c] else t
    return cells

# ---------- 总回路表：5 block，表头 Wire ID 定位，行距5.0 ----------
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

# ---------- 节点表：9列表头组，同 y 连排为一表，标题 IP 名在表头上方 ----------
groups = []  # (cav_x, hdr_y, cols_x)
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
print('node tables (header groups):', len(tables),
      'groups:', sum(len(t) for t in tables))

def table_title(tab):
    x_lo = tab[0][0] - 10
    x_hi = tab[-1][0] + 110
    y = tab[0][1]
    cands = [(x, t) for x, yy, t in texts
             if y + 2 < yy < y + 20 and x_lo < x < x_hi
             and re.fullmatch(r'IP[S0-9][A-Za-z0-9\-]*', t)]
    return sorted(cands)[-1][1] if cands else None

titled = [(table_title(t), t) for t in tables]
titled = [(n, t) for n, t in titled if n]
print('titled tables:', len(titled), [n for n, _ in titled][:20])

random.seed(SEED)
name, tab = random.choice(titled)
print(f'RANDOM seed={SEED} table={name} groups={len(tab)} '
      f'hdr_y={tab[0][1]:.1f} x0={tab[0][0]:.1f}')

# 行距4.25、首行 dy=4.25（探针实测）；Cav 列空两行止
rows = []
r = 1
empty_run = 0
while r <= 80:
    cy = tab[0][1] - 4.25 * r
    got = []
    for gx, gy, cols in tab:
        got.append(row_cells(cols, cy, gx - 6, gx + 102, 2.0))
    if all(not c[0] and not c[1] for c in got):
        empty_run += 1
        if empty_run >= 2:
            break
    else:
        empty_run = 0
        for gi, cells in enumerate(got):
            if cells[0] or cells[1]:
                rows.append(dict(zip(
                    ['cav', 'wire', 'color', 'size', 'material', 'option',
                     'terminal', 'seal', 'multicore'], cells),
                    group=gi, row=r))
    r += 1
print(f'{name} rows extracted: {len(rows)}')
for row in rows:
    print(row)

# ---------- 对比：名精确 + 端点/腔号，Option 先行 ----------
by_wire = {}
for m in master:
    by_wire.setdefault(m['wire'], []).append(m)

def cav_base(c):
    return re.split(r'[^0-9]', c)[0]

cmp_rows = []
for row in rows:
    if not row['wire']:
        cmp_rows.append({**row, 'verdict': 'no_wire_in_cav'})
        continue
    hits = by_wire.get(row['wire'], [])
    endpoint = [m for m in hits
                if (m['from'] == name and cav_base(m['from_pin']) == cav_base(row['cav']))
                or (m['to'] == name and cav_base(m['to_pin']) == cav_base(row['cav']))]
    if endpoint:
        verdict = 'match_name_endpoint_cav'
    elif hits:
        verdict = 'match_name_only'
    else:
        verdict = 'not_in_master'
    cmp_rows.append({**row, 'verdict': verdict,
                     'master_hits': [{k: m[k] for k in
                                      ('wire', 'color', 'size', 'length',
                                       'from', 'from_pin', 'to', 'to_pin')}
                                     for m in hits]})
from collections import Counter
print('verdicts:', Counter(c['verdict'] for c in cmp_rows))
for c in cmp_rows:
    print(c['cav'], c['wire'], c['option'], '->', c['verdict'], c.get('master_hits'))

res = {'seed': SEED, 'table': name, 'groups': len(tab),
       'hdr_y': tab[0][1], 'x0': tab[0][0],
       'master_rows': len(master), 'node_rows': rows, 'compare': cmp_rows,
       'verdicts': dict(Counter(c['verdict'] for c in cmp_rows))}
out = OUT / 'entity_table_pilot_20261220.json'
out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
(OUT / 'master_entity_20261220.json').write_text(
    json.dumps(master, ensure_ascii=False, indent=1), encoding='utf-8')
print('saved', out)
