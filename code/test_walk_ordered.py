# -*- coding: utf-8 -*-
"""有序单弧追踪 + 弧表 + 平行双线配对自测（GPT v2 P0-1/P0-2 整改）。

覆盖：横线/斜线/弯线有序性、分支即停并记录、deg2 中点起步双侧
分开（旧 BFS 96/101 步交错须消失）、近邻平行线不串线、弧表同弧
判定、平行双线同穿一区的配对硬约束（弧 ID 不同不许配）。

2026-12-03 自家审查 Y-1/Y-2 整改：配对约束改直测生产函数
skel_utils.same_path_via_zone（旧版自写弧 ID 相等判定、口径与
生产不一致）；补笔画桥接（排除笔画弧后拒绝）与区内多分支样例。
运行：
  PYTHONPATH=/home/hatch/workspace/.pylibs python3 test_walk_ordered.py
全部通过以 0 退出，任一失败以 1 退出。
"""
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

import skel_utils
import trace_tile

FAIL = []


def check(name, cond, detail=""):
    print("%s %s %s" % ("PASS" if cond else "FAIL", name, detail))
    if not cond:
        FAIL.append(name)


def make(shape, pixels):
    skel = np.zeros(shape, dtype=np.uint8)
    for (y, x) in pixels:
        skel[y, x] = 255
    deg = trace_tile.neighbor_degree(skel)
    return skel, deg


def adjacent_ok(path):
    return all(max(abs(path[i][0] - path[i + 1][0]),
                   abs(path[i][1] - path[i + 1][1])) == 1
               for i in range(len(path) - 1))


# 1. 横线 deg1 起步：有序、终点对
skel, deg = make((10, 30), [(5, x) for x in range(20)])
r = skel_utils.trace_arc_ordered(skel, deg, (5, 0))
s = r["sides"][0]
check("hline_ordered", adjacent_ok(s["path"]) and s["length"] == 19
      and s["end"] == (5, 19) and s["end_type"] == "endpoint")

# 2. 斜线（真 skeletonize 形态：对角步进）
pix = [(i, i) for i in range(15)]
skel, deg = make((20, 20), pix)
r = skel_utils.trace_arc_ordered(skel, deg, (0, 0))
s = r["sides"][0]
check("diag_ordered", adjacent_ok(s["path"]) and s["end"] == (14, 14),
      "len=%d" % s["length"])

# 3. 弯线（L 形）：有序走到另一端
pix = [(5, x) for x in range(10)] + [(y, 9) for y in range(6, 12)]
skel, deg = make((15, 15), pix)
r = skel_utils.trace_arc_ordered(skel, deg, (5, 0))
s = r["sides"][0]
check("bend_ordered", adjacent_ok(s["path"]) and s["end"] == (11, 9))

# 4. deg2 中点起步（旧病）：两侧分开、各有序、无交错
skel, deg = make((10, 40), [(5, x) for x in range(30)])
r = skel_utils.trace_arc_ordered(skel, deg, (5, 15))
check("midpoint_two_sides", len(r["sides"]) == 2
      and all(adjacent_ok(s["path"]) for s in r["sides"])
      and sorted(s["length"] for s in r["sides"]) == [14, 15]
      and sorted(s["end"] for s in r["sides"]) == [(5, 0), (5, 29)],
      "lens=%s" % [s["length"] for s in r["sides"]])
# walk_arc 兼容封装点列同样有序
n, et, end, path = skel_utils.walk_arc(skel, deg, (5, 15))
check("midpoint_walk_arc_ordered", adjacent_ok(path) and n == 29,
      "n=%d" % n)

# 5. 分支即停：T 形，从左端走停在分支点并记录分支邻居
pix = [(5, x) for x in range(15)] + [(y, 7) for y in range(6, 11)]
skel, deg = make((15, 20), pix)
r = skel_utils.trace_arc_ordered(skel, deg, (5, 0))
s = r["sides"][0]
check("branch_stop", s["end_type"] == "junction" and s["end"] in ((5, 6), (5, 7))
      and len(s["branch_neighbors"]) >= 2,
      "end=%s nbrs=%s" % (s["end"], s["branch_neighbors"]))

# 6. 近邻平行线（相距 3px）不串线
pix = [(3, x) for x in range(20)] + [(6, x) for x in range(20)]
skel, deg = make((12, 25), pix)
r = skel_utils.trace_arc_ordered(skel, deg, (3, 0))
s = r["sides"][0]
check("parallel_no_cross", s["end"] == (3, 19)
      and all(p[0] == 3 for p in s["path"]))

# 7. 弧表：一条线被特殊点（端点）界定，链内同弧 ID
skel, deg = make((10, 30), [(5, x) for x in range(20)])
amap, arcs = skel_utils.build_arc_table(skel, deg)
ids = {int(amap[5, x]) for x in range(1, 19)}
check("arc_table_single", len(ids) == 1 and list(ids)[0] >= 1,
      "ids=%s" % ids)

# 8. 平行双线同穿一区（两进两出）：挖区后 4 桩，弧 ID 两两分组，
#    跨线配对被硬约束拒绝（弧 ID 不同）
pix = [(3, x) for x in range(30)] + [(8, x) for x in range(30)]
skel0, deg0 = make((14, 34), pix)
amap0, _ = skel_utils.build_arc_table(skel0, deg0)
zone = np.zeros((14, 34), dtype=bool)
zone[:, 13:18] = True
skel_cut = skel0.copy()
skel_cut[zone] = 0
deg_cut = trace_tile.neighbor_degree(skel_cut)
stubs = [(3, 12), (3, 18), (8, 12), (8, 18)]
arc_ids = {p: int(amap0[p]) for p in stubs}
check("parallel_arc_ids", arc_ids[(3, 12)] == arc_ids[(3, 18)]
      and arc_ids[(8, 12)] == arc_ids[(8, 18)]
      and arc_ids[(3, 12)] != arc_ids[(8, 12)],
      "ids=%s" % arc_ids)


def stub_dict(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0[p])}


# 9. 生产硬约束直测（自家审查 Y-1：调 skel_utils.same_path_via_zone，
#    不再自写弧 ID 相等判定）。两进两出：同线放行、跨线拒绝。
check("parallel_pair_constraint_production",
      skel_utils.same_path_via_zone(skel0, amap0, zone,
                                    stub_dict((3, 12)),
                                    stub_dict((3, 18)), pad=4)
      and skel_utils.same_path_via_zone(skel0, amap0, zone,
                                        stub_dict((8, 12)),
                                        stub_dict((8, 18)), pad=4)
      and not skel_utils.same_path_via_zone(skel0, amap0, zone,
                                            stub_dict((3, 12)),
                                            stub_dict((8, 18)), pad=4)
      and not skel_utils.same_path_via_zone(skel0, amap0, zone,
                                            stub_dict((3, 12)),
                                            stub_dict((8, 12)), pad=4))

# 10. 笔画桥接（自家审查 Y-2）：区内一笔竖笔画同时触到两条平行
#     线时，不排除笔画弧会借桥误配（断言旧行为存在，证明样例
#     真桥接）；排除笔画弧后跨线拒绝、同线仍放行。
pix2 = pix + [(y, 15) for y in range(3, 9)]
skel0b, deg0b = make((14, 34), pix2)
amap0b, _ = skel_utils.build_arc_table(skel0b, deg0b)
stroke_arc = int(amap0b[5, 15])


def stub_dict_b(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0b[p])}


check("stroke_bridge_without_exclusion",
      stroke_arc >= 1
      and skel_utils.same_path_via_zone(skel0b, amap0b, zone,
                                        stub_dict_b((3, 12)),
                                        stub_dict_b((8, 18)), pad=4),
      "stroke_arc=%d" % stroke_arc)
check("stroke_bridge_excluded",
      not skel_utils.same_path_via_zone(
          skel0b, amap0b, zone, stub_dict_b((3, 12)),
          stub_dict_b((8, 18)), pad=4, exclude_arc_ids={stroke_arc})
      and skel_utils.same_path_via_zone(
          skel0b, amap0b, zone, stub_dict_b((3, 12)),
          stub_dict_b((3, 18)), pad=4, exclude_arc_ids={stroke_arc}))

# 11. 多分支（GPT §5 P0-1）：一条线在区内分出支线，分支点把原
#     弧切成两段，两桩弧 ID 不同但经区内骨架连通，生产约束放行。
pix3 = [(5, x) for x in range(30)] + [(y, 15) for y in range(6, 11)]
skel0c, deg0c = make((14, 34), pix3)
amap0c, _ = skel_utils.build_arc_table(skel0c, deg0c)


def stub_dict_c(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0c[p])}


check("branch_in_zone_same_path",
      stub_dict_c((5, 12))["orig_arc_id"]
      != stub_dict_c((5, 18))["orig_arc_id"]
      and skel_utils.same_path_via_zone(skel0c, amap0c, zone,
                                        stub_dict_c((5, 12)),
                                        stub_dict_c((5, 18)), pad=4),
      "ids=%s/%s" % (stub_dict_c((5, 12))["orig_arc_id"],
                     stub_dict_c((5, 18))["orig_arc_id"]))

print("\n%s（%d 项失败）" % ("全部通过" if not FAIL else "有失败", len(FAIL)))
sys.exit(1 if FAIL else 0)
