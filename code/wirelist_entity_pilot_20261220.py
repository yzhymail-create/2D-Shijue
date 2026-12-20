# -*- coding: utf-8 -*-
"""总回路表实体提取试点（2026-12-20 用户裁定）。
框住表: 以表头 Wire ID 定位总表各 block, 表头文字 x 定 14 列,
行距 5.0 定行; DXF MTEXT/TEXT 实体文字按最近列/行归位, 不做识别。
视觉读数(wirelist_frame_pilot 逐格 OCR)只作校核对比。
纯视觉铁律只约束线束路径图形; 表格实体提取用户已批准。先试点不全量。
"""
import json, random, re
from pathlib import Path
import ezdxf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa/tilewise_pilot_20261216"
DXF = ROOT / "input/unpacked/yibiao.dxf"
HDR = ['Wire ID','Color','Size / Gauge','Length','From','Pin','Loc',
       'To','Pin','Loc','Terminal 1','Seal 1','Terminal 2','Seal 2']

def clean(t):
    t = re.sub(r'\\[A-Za-z][^;]*;', '', t)          # \W0.6; \C7; 等格式码
    t = t.replace('\\o\\l', '').replace('\\o', '').replace('\\l', '')
    t = t.replace('{', '').replace('}', '').replace('\\P', ' ')
    return t.strip()

doc = ezdxf.readfile(str(DXF))
texts = []
for e in doc.modelspace():
    if e.dxftype() in ('TEXT', 'MTEXT'):
        p = e.dxf.insert
        t = clean(e.dxf.text if e.dxftype() == 'TEXT' else e.text)
        if t:
            texts.append((p.x, p.y, t))

# 总表 block: 表头 Wire ID 在 y≈921.7, x>28500, 共 5 个
heads = sorted((x, y) for x, y, t in texts if t == 'Wire ID' and x > 28500 and 900 < y < 940)
print('blocks:', [(round(x, 1), round(y, 1)) for x, y in heads])

def extract_block(hx, hy, row_from, row_to):
    # 列 x: 表头行 14 个表头文字的 insert x
    hdr = sorted((x, t) for x, y, t in texts
                 if abs(y - hy) < 2.5 and hx - 5 < x < hx + 200)
    cols = [x for x, _ in hdr]
    assert [t for _, t in hdr] == HDR, hdr
    rows = []
    for r in range(row_from, row_to + 1):
        cy = hy - 5.0 * r                     # 第 r 行文字基线 y(行距5)
        cells = [''] * 14
        for x, y, t in texts:
            if hx - 5 < x < hx + 200 and abs(y - cy) < 2.5:
                c = min(range(14), key=lambda i: abs(cols[i] - x))
                if abs(cols[c] - x) < 8:
                    cells[c] = (cells[c] + ' ' + t).strip() if cells[c] else t
        rows.append(cells)
    return cols, rows

# 试点段1: block0 前20行 vs 视觉逐格读数
cols, ent = extract_block(*heads[0], 1, 20)
vis = json.loads((OUT / 'wirelist_frame_pilot_20261220.json').read_text(encoding='utf-8'))
vrows = vis['new_rows']
diffs = []
for r in range(20):
    for c in range(14):
        a, b = ent[r][c], vrows[r][c].strip()
        if a != b and not (a == '-' and b == ''):   # Seal '-' 视觉读空, 等价
            diffs.append({'row': r + 1, 'col': HDR[c], 'entity': a, 'visual': b})
print(f'block0 rows1-20 cells 280, diffs(excl seal dash) {len(diffs)}')
for d in diffs:
    print(' DIFF', d)

# 试点段2: 随机一段 vs 旧整表OCR(411) wire/from/to/length
random.seed(20261220)
blk = random.randrange(4)  # block4仅11行
start = random.randrange(1, 81)
_, ent2 = extract_block(*heads[blk], start, start + 19)
old = {(w['block'], w['row']): w for w in json.loads(
    (Path.home() / 'workspace/proactivity/ac03_diff_20261219/wirelist_check_full.json')
    .read_text(encoding='utf-8'))['wires']}
cmp2 = []
for i, cells in enumerate(ent2):
    w = old.get((blk, start + i))
    if w:
        cmp2.append({'row': start + i, 'entity_wire': cells[0], 'old_wire': w['wire'],
                     'entity_from': cells[4], 'old_from': w['from'],
                     'entity_to': cells[7], 'old_to': w['to'],
                     'entity_len': cells[3], 'old_len': str(w['length'])})
agree = {k: sum(1 for c in cmp2 if c['entity_' + k] == c['old_' + k])
         for k in ('wire', 'from', 'to', 'len')}
print(f'random block{blk} rows{start}-{start+19} vs old OCR agree {agree}/{len(cmp2)}')
for c in cmp2:
    if c['entity_wire'] != c['old_wire'] or c['entity_len'] != c['old_len']:
        print(' DIFF2', c)

res = {'blocks': heads, 'cols_block0': cols, 'entity_rows_block0_1_20': ent,
       'visual_diffs': diffs,
       'random_segment': {'block': blk, 'rows': [start, start + 19],
                          'agree_vs_old_ocr': agree, 'n': len(cmp2), 'rows_cmp': cmp2}}
(OUT / 'wirelist_entity_pilot_20261220.json').write_text(
    json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
print('saved', OUT / 'wirelist_entity_pilot_20261220.json')
