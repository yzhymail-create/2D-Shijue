# -*- coding: utf-8 -*-
"""整图核对图：数据准备。只读 params.json + stitch_result，不改识别代码。
坐标：tile 内 px -> drawing: x = x1 + px/ppu, y = y2 - py/ppu（已用原图验证：82.5% 链点落在黑线上）
总图底图 qa/overview.png: px = x - 25559.06, py = 1139.07 - y（已验证）
"""
import json, glob, math, os
from collections import defaultdict

ROOT = os.path.expanduser('~/workspace/harness_2d_reverse')
OUT = os.path.join(ROOT, 'qa/stitch_pilot/whole_image_check_20261208')

def to_draw(bbox, ppu, px, py):
    return (bbox[0] + px / ppu, bbox[3] - py / ppu)

def load_all():
    segs, nodes, conns = [], {}, []
    for f in sorted(glob.glob(os.path.join(ROOT, 'qa/tiles/T_*/params.json'))):
        p = json.load(open(f, encoding='utf-8'))
        tile = p['tile']; bbox = p['bbox_drawing']; ppu = p['px_per_unit']
        for topo_name in ('formal_topology', 'candidate_topology'):
            topo = p[topo_name]
            for s in topo.get('segments', []):
                chain = [to_draw(bbox, ppu, px, py) for px, py in s['path_px']]
                if len(chain) < 2:
                    continue
                segs.append({'seg_id': f"{tile}:{topo_name[:3]}:{s['seg_id']}", 'tile': tile,
                             'kind': 'formal' if topo_name.startswith('formal') else 'candidate',
                             'chain': chain, 'end_nodes': s.get('end_nodes', [])})
        for n in p['formal_topology'].get('nodes', []):
            key = (tile, n['machine_id'])
            nodes[key] = {'tile': tile, 'machine_id': n['machine_id'],
                          'xy': tuple(n['drawing_xy']), 'degree': n.get('degree', 0),
                          'label': n.get('drawing_label') or '', 'kind': n.get('kind', '')}
        for c in p['formal_topology'].get('connectors', []):
            conns.append({'tile': tile, 'connector_id': c['connector_id'],
                          'label': c.get('drawing_label') or '',
                          'function_name': c.get('function_name') or '',
                          'xy': tuple(c['bbox_drawing'][:2]) if c.get('bbox_drawing') else None,
                          'bbox': c.get('bbox_drawing'), 'node_id': c.get('node_id')})
    return segs, nodes, conns

def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])

def seg_len(chain):
    return sum(dist(chain[i], chain[i + 1]) for i in range(len(chain) - 1))

def dedupe(segs, tol=4.0):
    """跨块重复观测去重：两端点都在容差内即同一段，留链点多的。"""
    kept = []
    for s in sorted(segs, key=lambda s: -len(s['chain'])):
        a0, a1 = s['chain'][0], s['chain'][-1]
        dup = False
        for k in kept:
            b0, b1 = k['chain'][0], k['chain'][-1]
            if (dist(a0, b0) <= tol and dist(a1, b1) <= tol) or \
               (dist(a0, b1) <= tol and dist(a1, b0) <= tol):
                dup = True
                break
        if not dup:
            kept.append(s)
    return kept

class DSU:
    def __init__(self, n):
        self.p = list(range(n))
    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb

def build():
    segs, nodes, conns = load_all()
    formal = [s for s in segs if s['kind'] == 'formal']
    cand = [s for s in segs if s['kind'] == 'candidate']
    f_kept = dedupe(formal)
    c_kept = dedupe(cand)
    # 候选中与正式重复的去掉（只留正式没有的）
    c_only = []
    for s in c_kept:
        a0, a1 = s['chain'][0], s['chain'][-1]
        dup = any((dist(a0, k['chain'][0]) <= 4.0 and dist(a1, k['chain'][-1]) <= 4.0) or
                  (dist(a0, k['chain'][-1]) <= 4.0 and dist(a1, k['chain'][0]) <= 4.0)
                  for k in f_kept)
        if not dup:
            c_only.append(s)
    # 连通片：端点 4mm 内相连
    n = len(f_kept)
    dsu = DSU(n)
    ends = []
    for i, s in enumerate(f_kept):
        ends.append((s['chain'][0], i)); ends.append((s['chain'][-1], i))
    # 空间哈希 8mm 格
    grid = defaultdict(list)
    for pt, i in ends:
        grid[(int(pt[0] // 8), int(pt[1] // 8))].append((pt, i))
    for pt, i in ends:
        gx, gy = int(pt[0] // 8), int(pt[1] // 8)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for pt2, j in grid.get((gx + dx, gy + dy), []):
                    if j > i and dist(pt, pt2) <= 4.0:
                        dsu.union(i, j)
    comps = defaultdict(list)
    for i in range(n):
        comps[dsu.find(i)].append(i)
    comp_list = []
    for root, idxs in comps.items():
        L = sum(seg_len(f_kept[i]['chain']) for i in idxs)
        comp_list.append({'idxs': idxs, 'length': L, 'n_seg': len(idxs)})
    comp_list.sort(key=lambda c: -c['length'])
    # 端点度数：统计每个段端点附近的连接段数
    stats = {'raw_formal': len(formal), 'raw_candidate': len(cand),
             'dedup_formal': len(f_kept), 'dedup_candidate': len(c_kept),
             'candidate_only': len(c_only), 'components': len(comp_list),
             'comp_sizes': [c['n_seg'] for c in comp_list[:30]],
             'comp_lengths': [round(c['length'], 1) for c in comp_list[:30]]}
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    json.dump({'formal': f_kept, 'candidate_only': c_only,
               'components': [{'idxs': c['idxs'], 'length': c['length']} for c in comp_list]},
              open(os.path.join(OUT, 'paths_data.json'), 'w', encoding='utf-8'))
    json.dump({'nodes': list(nodes.values()), 'connectors': conns},
              open(os.path.join(OUT, 'nodes_data.json'), 'w', encoding='utf-8'))
    return stats

if __name__ == '__main__':
    build()
