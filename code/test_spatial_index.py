# -*- coding: utf-8 -*-
"""空间索引等价性对照测试（2026-12-05，GPT 方案审核 P0-2）。

验收：同一输入下新（网格索引）旧（全对扫描 oracle）候选集合
完全相等——合成随机样本（点/bbox/跨 tile 互斥/长弧跨格/贴边）
+ 真实 14 块观测（stitch_pilot TILES 经 load_tile/
build_observations 登记的 nodes/junctions/arcs/zones 四类召回）。
用法：python3 code/test_spatial_index.py（项目根目录运行）
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import spatial_index as si

N_PASS = 0


def ok(cond, msg):
    global N_PASS
    assert cond, msg
    N_PASS += 1
    print("PASS", msg)


# ---------- 合成：点 ----------
rng = random.Random(20261205)
for trial, (n, tol) in enumerate([(0, 25.0), (1, 25.0), (50, 2.0),
                                  (300, 25.0), (300, 6.0), (200, 0.5)]):
    pts = [(rng.uniform(0, 500), rng.uniform(0, 300)) for _ in range(n)]
    tiles = [rng.choice(["A", "B", "C"]) for _ in range(n)]
    ok(si.point_candidate_pairs(pts, tol, tiles)
       == si.brute_point_candidate_pairs(pts, tol, tiles),
       f"合成点 trial{trial} n={n} tol={tol} 跨tile互斥集合相等")
    ok(si.point_candidate_pairs(pts, tol)
       == si.brute_point_candidate_pairs(pts, tol),
       f"合成点 trial{trial} 无tile过滤集合相等")
# 恰在容差边界与格边界
pts = [(0.0, 0.0), (25.0, 0.0), (25.0001, 0.0), (50.0, 50.0), (24.9, 24.9)]
ok(si.point_candidate_pairs(pts, 25.0)
   == si.brute_point_candidate_pairs(pts, 25.0), "点容差/格边界集合相等")

# ---------- 合成：bbox ----------
for trial, (n, tol) in enumerate([(0, 6.0), (2, 6.0), (200, 6.0),
                                  (200, 0.0), (150, 25.0)]):
    bbs = []
    for _ in range(n):
        x, y = rng.uniform(0, 500), rng.uniform(0, 300)
        w = rng.choice([rng.uniform(0, 20), rng.uniform(0, 400)])  # 含长弧
        h = rng.uniform(0, 30)
        bbs.append([x, y, x + w, y + h])
    tiles = [rng.choice(["A", "B"]) for _ in range(n)]
    ok(si.bbox_candidate_pairs(bbs, tol, tiles)
       == si.brute_bbox_candidate_pairs(bbs, tol, tiles),
       f"合成bbox trial{trial} n={n} tol={tol} 集合相等")
bbs = [[0, 0, 10, 10], [16, 0, 20, 10], [16.1, 0, 20, 10], [10, 10, 30, 30]]
ok(si.bbox_candidate_pairs(bbs, 6.0)
   == si.brute_bbox_candidate_pairs(bbs, 6.0), "bbox间隙/贴边边界集合相等")
ok(si.bbox_candidate_pairs(bbs, -6.0)
   == si.brute_bbox_candidate_pairs(bbs, -6.0),
   "bbox负tol回退oracle集合相等（审查🟡-1）")
neg_pts = [(-100.5, -50.5), (-90.0, -50.0), (-200.0, 300.0), (0.0, 0.0)]
ok(si.point_candidate_pairs(neg_pts, 25.0)
   == si.brute_point_candidate_pairs(neg_pts, 25.0), "负坐标点集合相等")
neg_bbs = [[-100, -100, -90, -90], [-84, -100, -80, -90], [50, 50, 60, 60]]
ok(si.bbox_candidate_pairs(neg_bbs, 6.0)
   == si.brute_bbox_candidate_pairs(neg_bbs, 6.0), "负坐标bbox集合相等")

# ---------- 真实 14 块观测 ----------
import stitch_pilot as sp

# CI 数据策略 B（2026-12-14）：14 块 channel_fix JSON 与骨架图
# 是真实数据，不进仓库；缺失时显式跳过真实部分（合成 oracle
# 对照照常跑），不合成、不冒充通过。清单见
# docs/CI真实数据清单_20261214.md。
_missing = []
for _tid, _rel in sp.TILES:
    _jp = config.ROOT / _rel
    if not _jp.exists():
        _missing.append(_rel)
        continue
    _skel = json.loads(_jp.read_text(encoding="utf-8")).get(
        "skeleton_final_png")
    if _skel and not (_jp.parent / _skel).exists():
        _missing.append(str(Path(_rel).parent / _skel))
if _missing:
    print("SKIP 真实 14 块观测：真实块数据不在仓库（缺 %d 个文件，"
          "首个 %s）。完整数据在本地/Dropbox，清单见 "
          "docs/CI真实数据清单_20261214.md"
          % (len(_missing), _missing[0]))
    print(f"ALL PASS {N_PASS}/{N_PASS}"
          "（仅合成部分，真实部分显式跳过）")
    sys.exit(0)

all_obs = {"arcs": [], "junctions": [], "nodes": [], "zones": [], "bx": []}
for tid, rel in sp.TILES:
    # 测试 oracle 直读真实观测（不经门禁、不写拼接产物），
    # 显式 allow_unverified（自家审查 🟡-4）
    t = sp.load_tile(tid, rel, allow_unverified=True)
    o = sp.build_observations(t)
    for k in all_obs:
        all_obs[k].extend(o[k])
print("真实观测数:", {k: len(v) for k, v in all_obs.items()})

for name, items, tol in [
        ("nodes", all_obs["nodes"], config.STITCH_NODE_RECALL_TOL_UNITS),
        ("junctions", all_obs["junctions"], config.STITCH_JUNCTION_TOL_UNITS)]:
    pts = [tuple(it["drawing"]) for it in items]
    tiles = [it["tile"] for it in items]
    ok(si.point_candidate_pairs(pts, tol, tiles)
       == si.brute_point_candidate_pairs(pts, tol, tiles),
       f"真实{name} 点召回集合相等（{len(items)} 观测）")

arcs = [a for a in all_obs["arcs"]
        if a["length_px"] >= config.STITCH_MIN_ARC_LEN_PX]
bbs = [list(a["bbox_drawing"]) for a in arcs]
tiles = [a["tile"] for a in arcs]
ok(si.bbox_candidate_pairs(bbs, config.STITCH_ARC_RECALL_TOL_UNITS, tiles)
   == si.brute_bbox_candidate_pairs(
       bbs, config.STITCH_ARC_RECALL_TOL_UNITS, tiles),
   f"真实arcs bbox召回集合相等（{len(arcs)} 观测）")

zones = all_obs["zones"]
ok(sp._recall_zone_pairs(zones) == sorted(
    set(si.brute_point_candidate_pairs(
        [tuple(z["drawing"]) for z in zones],
        config.STITCH_ZONE_RECALL_TOL_UNITS,
        [z["tile"] for z in zones]))
    | {(i, j) for i, j in si.brute_bbox_candidate_pairs(
        [list(z["bbox_drawing"]) for z in zones], 0.0,
        [z["tile"] for z in zones])
       if sp._bbox_overlap_area(zones[i]["bbox_drawing"],
                                zones[j]["bbox_drawing"]) > 0}),
   f"真实zones 召回（距离或bbox重叠）集合相等（{len(zones)} 观测）")

print(f"ALL PASS {N_PASS}/{N_PASS}")
