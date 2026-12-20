# -*- coding: utf-8 -*-
"""随机节点表实体提取 vs 总表实体提取对应试点（2026-12-20）。
随机种子202612200845抽节点表头: 首抽IP47(当日已试点)弃, 次抽表头
(26716.5,103.1) 40针表(IP12 5G-TBOX, 4列组x10行, 每组9列)。
节点表与总表都用DXF实体文字按格归位, 对比导线名/端点腔号是否对应。
"""
import json, re
from pathlib import Path
import ezdxf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa/tilewise_pilot_20261216"

def clean(t):
    t = re.sub(r'\\[A-Za-z][^;]*;', '', t)
    t = t.replace('\\o\\l', '').replace('\\o', '').replace('\\l', '')
    return t.replace('{', '').replace('}', '').replace('\\P', ' ').strip()

doc = ezdxf.readfile(str(ROOT / "input/unpacked/yibiao.dxf"))
texts = []
for e in doc.modelspace():
    if e.dxftype() in ('TEXT', 'MTEXT'):
        p = e.dxf.insert
        t = clean(e.dxf.text if e.dxftype() == 'TEXT' else e.text)
        if t:
            texts.append((p.x, p.y, t))

# --- 节点表: 4列组, 组头x间隔81.4, 行距4.25, 每组9列 ---
HX, HY = 26716.48315328634, 103.07491582801485
node_rows = []
for g in range(4):
    gx = HX + g * 81.43
    hdr = sorted((x, t) for x, y, t in texts if abs(y - HY) < 1.5 and gx - 8 < x < gx + 75)
    cols = [x for x, _ in hdr]
    print('group', g, [t for _, t in hdr])
    for r in range(10):
        cy = HY - 4.25 * (r + 1)
        cells = [''] * len(cols)
        for x, y, t in texts:
            if gx - 8 < x < gx + 75 and abs(y - cy) < 2.1:
                c = min(range(len(cols)), key=lambda i: abs(cols[i] - x))
                if abs(cols[c] - x) < 6:
                    cells[c] = (cells[c] + ' ' + t).strip() if cells[c] else t
        node_rows.append(cells)
        print(cells)

# --- 总表实体: 5 block 全部行 wire/from/pin/to/pin ---
heads = sorted((x, y) for x, y, t in texts if t == 'Wire ID' and x > 28500 and 900 < y < 940)
master = []
for hx, hy in heads:
    hdr = sorted((x, t) for x, y, t in texts if abs(y - hy) < 2.5 and hx - 5 < x < hx + 200)
    cols = [x for x, _ in hdr]
    for r in range(1, 130):
        cy = hy - 5.0 * r
        cells = [''] * 14
        for x, y, t in texts:
            if hx - 5 < x < hx + 200 and abs(y - cy) < 2.5:
                c = min(range(14), key=lambda i: abs(cols[i] - x))
                if abs(cols[c] - x) < 8:
                    cells[c] = (cells[c] + ' ' + t).strip() if cells[c] else t
        if cells[0]:
            master.append(cells)
print('master entity rows', len(master))
mwires = {m[0] for m in master}

# --- 对应检查 ---
res = []
for cells in node_rows:
    cav, wire, option = cells[0], cells[1], cells[5]
    exact = wire in mwires
    # 总表中端点为IP12且腔号相同行
    end_rows = [m[0] for m in master
                if (m[4] == 'IP12' and m[5] == cav) or (m[7] == 'IP12' and m[8] == cav)]
    res.append({'cav': cav, 'wire': wire, 'option': option,
                'exact_in_master': exact, 'master_rows_at_IP12_cav': end_rows})
    print(cav, wire, option, 'exact' if exact else '-', 'master@IP12/', cav, end_rows)
n_exact = sum(1 for r in res if r['exact_in_master'] and r['wire'])
n_wire = sum(1 for r in res if r['wire'])
print(f'node wires {n_wire}, exact name in master {n_exact}')
(OUT / 'node_table_entity_pilot_20261220.json').write_text(json.dumps(
    {'node_table': 'IP12(5G-TBOX) header(26716.5,103.1)', 'rows': node_rows,
     'master_rows': len(master), 'compare': res,
     'exact': n_exact, 'n_wire': n_wire}, ensure_ascii=False, indent=1), encoding='utf-8')
