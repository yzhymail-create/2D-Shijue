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

# 12. P0-1 find_path_via_zone 返回有序路径+弧证据（唯一解直通）
fp = skel_utils.find_path_via_zone(skel0, amap0, zone,
                                   stub_dict((3, 12)),
                                   stub_dict((3, 18)), pad=4)
check("find_path_unique_ordered",
      fp["ok"] and fp["path"][0] == (3, 12) and fp["path"][-1] == (3, 18)
      and adjacent_ok(fp["path"]) and len(fp["path_arc_ids"]) >= 1
      and not fp["alt_route"],
      "pathlen=%d arcs=%s" % (len(fp["path"]), fp["path_arc_ids"]))

# 13. P0-1 无解：平行双线跨线 find_path 不连通、路径为空
fp = skel_utils.find_path_via_zone(skel0, amap0, zone,
                                   stub_dict((3, 12)),
                                   stub_dict((8, 18)), pad=4)
check("find_path_no_solution",
      not fp["ok"] and fp["path"] == [] and not fp["alt_route"],
      "reason=%s" % fp["reason"])

# 14. P0-1 窗口外特殊点链不得借道：横线 y=5 上 x=10/11/12 三个
#     deg3 特殊点成链（各带下行小tick），中间特殊点 (5,11) 不与
#     两目标弧邻接、又不在区内 → 新规则拒（旧整窗放开会连通）。
pix4 = [(5, x) for x in range(30)] + [(6, 10), (6, 11), (6, 12)]
skel0d, deg0d = make((12, 34), pix4)
amap0d, _ = skel_utils.build_arc_table(skel0d, deg0d)
zone_d = np.zeros((12, 34), dtype=bool)
zone_d[:, 20:25] = True


def stub_dict_d(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0d[p])}


fp = skel_utils.find_path_via_zone(skel0d, amap0d, zone_d,
                                   stub_dict_d((5, 8)),
                                   stub_dict_d((5, 14)), pad=16)
check("special_chain_outside_zone_refused",
      int(amap0d[5, 11]) == 0 and not fp["ok"],
      "reason=%s" % fp["reason"])

# 15. P0-1 多路线：区内两条等直平行股（y=3/y=7，中段无直行）→
#     alt_route 真、ok 假（多解待确认，不自动选一条）
pix5 = [(5, x) for x in range(30) if not (14 <= x <= 16)] + \
    [(y, 13) for y in range(3, 8)] + [(y, 17) for y in range(3, 8)] + \
    [(3, x) for x in range(13, 18)] + [(7, x) for x in range(13, 18)]
skel0e, deg0e = make((12, 34), pix5)
amap0e, _ = skel_utils.build_arc_table(skel0e, deg0e)
zone_e = np.zeros((12, 34), dtype=bool)
zone_e[:, 12:19] = True


def stub_dict_e(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0e[p])}


fp = skel_utils.find_path_via_zone(skel0e, amap0e, zone_e,
                                   stub_dict_e((5, 11)),
                                   stub_dict_e((5, 19)), pad=4)
check("alt_route_double_strand_pending",
      fp["alt_route"] and not fp["ok"] and len(fp["path"]) > 0,
      "reason=%s alt_dev=%s alt_chord=%s main_chord=%s"
      % (fp["reason"], fp["alt_max_dev_px"], fp["alt_chord_dev_px"],
         fp["main_chord_dev_px"]))

# 15b. 详图笔画式鼓包绕行（直行+上方绕行）不算竞争路线：备选路
#      对弦垂距远大于主路径 → alt_route 假、ok 真（实测 tileA
#      CZ01 备选路偏离 5-11px、主路径垂距 1.0px 同型）
pix5b = [(8, x) for x in range(30)] + \
    [(y, 13) for y in range(1, 8)] + [(1, x) for x in range(13, 18)] + \
    [(y, 17) for y in range(1, 8)]
skel0f, deg0f = make((16, 34), pix5b)
amap0f, _ = skel_utils.build_arc_table(skel0f, deg0f)
zone_f = np.zeros((16, 34), dtype=bool)
zone_f[:, 12:19] = True


def stub_dict_f(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap0f[p])}


fp = skel_utils.find_path_via_zone(skel0f, amap0f, zone_f,
                                   stub_dict_f((8, 11)),
                                   stub_dict_f((8, 19)), pad=4)
check("bulge_detour_not_competing",
      fp["ok"] and not fp["alt_route"] and fp["alt_max_dev_px"] > 3.0,
      "alt_dev=%s alt_chord=%s main_chord=%s"
      % (fp["alt_max_dev_px"], fp["alt_chord_dev_px"],
         fp["main_chord_dev_px"]))

# 16. P0-1 配对唯一性：唯一解 chosen、多解 ambiguous、无解空
chosen, amb = skel_utils.select_unique_pairs([(0, 1, 0.9)], 0.15)
check("pairing_unique", chosen == [(0, 1, 0.9)] and not amb)
chosen, amb = skel_utils.select_unique_pairs(
    [(0, 1, 0.9), (0, 2, 0.85)], 0.15)
check("pairing_multi_ambiguous", not chosen and amb == {0, 1},
      "chosen=%s amb=%s" % (chosen, amb))
chosen, amb = skel_utils.select_unique_pairs([], 0.15)
check("pairing_no_solution", not chosen and not amb)
chosen, amb = skel_utils.select_unique_pairs(
    [(0, 1, 0.95), (0, 2, 0.5), (2, 3, 0.9)], 0.15)
check("pairing_two_unique", chosen == [(0, 1, 0.95), (2, 3, 0.9)]
      and not amb, "chosen=%s" % chosen)

# 17. P0-2 弦线垂距：直通=0、弧线/折线超阈值、分支附近直通小
check("chord_dev_straight",
      skel_utils.path_chord_deviation([(5, x) for x in range(20)]) == 0.0)
arc_path = [(int(round(10 - 8 * np.sin(np.pi * i / 19))), i)
            for i in range(20)]
check("chord_dev_arc_large",
      skel_utils.path_chord_deviation(arc_path) > 3.0,
      "dev=%.1f" % skel_utils.path_chord_deviation(arc_path))
bend_path = [(5, x) for x in range(10)] + [(y, 9) for y in range(6, 15)]
check("chord_dev_bend_large",
      skel_utils.path_chord_deviation(bend_path) > 3.0,
      "dev=%.1f" % skel_utils.path_chord_deviation(bend_path))
# 分支附近：主线直通带一支线（支线不入路径），垂距仍为 0
fp = skel_utils.find_path_via_zone(skel0c, amap0c, zone,
                                   stub_dict_c((5, 12)),
                                   stub_dict_c((5, 18)), pad=4)
check("chord_dev_branch_near_straight",
      fp["ok"] and skel_utils.path_chord_deviation(fp["path"]) == 0.0)

# 18. GPT 第三轮复核 P0-1：arc_seq 长度 ≤2 时多路径检测（边排除
#     验证）。旧版内点弧为空→检查跳过，竞争路线漏检且无证据。
# 18a. 上线带 tick 特殊点 S，桩在 S 两侧弧（arc_seq=2）；区内
#      下股（竖线在 x=10/20 接回上线）为竞争路线（更长，不并
#      列）→ 证据必须记录（alt_len 非空、偏离>3），并列判据不
#      触发故 ok 真。旧版此情形多解检查跳过、alt_len 恒空。
pix6 = [(5, x) for x in range(31)] + [(9, x) for x in range(10, 21)] + \
    [(y, 10) for y in range(6, 9)] + [(y, 20) for y in range(6, 9)] + \
    [(6, 15)]
skel6, deg6 = make((14, 34), pix6)
amap6, _ = skel_utils.build_arc_table(skel6, deg6)
zone6 = np.zeros((14, 34), dtype=bool)
zone6[:, 10:21] = True


def stub6(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap6[p])}


fp = skel_utils.find_path_via_zone(skel6, amap6, zone6,
                                   stub6((5, 12)), stub6((5, 18)), pad=4)
check("len2_competitor_evidence_recorded",
      len(fp["path_arc_ids"]) == 2 and fp["alt_len_px"] is not None
      and fp["alt_max_dev_px"] > 3.0 and fp["ok"] and not fp["alt_route"],
      "arcs=%s alt_len=%s alt_dev=%s"
      % (fp["path_arc_ids"], fp["alt_len_px"], fp["alt_max_dev_px"]))

# 18b. 两弧直连无竞争（tick 特殊点、单线）→ 唯一通过、无备选证据
pix7 = [(5, x) for x in range(31)] + [(6, 15)]
skel7, deg7 = make((12, 34), pix7)
amap7, _ = skel_utils.build_arc_table(skel7, deg7)


def stub7(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap7[p])}


fp = skel_utils.find_path_via_zone(skel7, amap7, zone6,
                                   stub7((5, 3)), stub7((5, 27)), pad=12)
# 边排除会找到绕 tick 特殊点的斜邻捷径（偏离 1px 抖动级），
# 只记证据不判多解；断言无偏离>3 的竞争路线
check("len2_unique_no_competitor",
      len(fp["path_arc_ids"]) == 2 and fp["ok"]
      and fp["alt_max_dev_px"] <= 3.0 and not fp["alt_route"],
      "arcs=%s alt_len=%s alt_dev=%s"
      % (fp["path_arc_ids"], fp["alt_len_px"], fp["alt_max_dev_px"]))

# 18c. len2 并列竞争（手定弧图：双股等长，左股+上股并为一弧，
#      主路 arc_seq=2）→ 多解挂起 ok 假、alt 真
amap5h = amap0e.copy()
left_id = int(amap0e[5, 5])
upper_id = int(amap0e[3, 15])
amap5h[amap5h == left_id] = upper_id
fp = skel_utils.find_path_via_zone(
    skel0e, amap5h, zone_e,
    {"x": 11, "y": 5, "orig_arc_id": upper_id},
    {"x": 19, "y": 5, "orig_arc_id": int(amap5h[5, 19])}, pad=4)
check("len2_tie_competitor_pending",
      len(fp["path_arc_ids"]) == 2 and fp["alt_route"] and not fp["ok"],
      "arcs=%s reason=%s" % (fp["path_arc_ids"], fp["reason"]))

# 18d. 三岔：T 形分支在区内，支线为死端不连通对侧 → 唯一通过
fp = skel_utils.find_path_via_zone(skel0c, amap0c, zone,
                                   stub_dict_c((5, 8)),
                                   stub_dict_c((5, 22)), pad=8)
check("t_junction_unique", fp["ok"] and not fp["alt_route"],
      "arcs=%s" % fp["path_arc_ids"])

# 18e. 共享弧段后分离再汇合（两股等长）→ 多解挂起
pix8 = [(5, x) for x in range(31) if not (13 <= x <= 17)] + \
    [(y, 12) for y in range(3, 8)] + [(y, 18) for y in range(3, 8)] + \
    [(3, x) for x in range(12, 19)] + [(7, x) for x in range(12, 19)]
skel8, deg8 = make((12, 34), pix8)
amap8, _ = skel_utils.build_arc_table(skel8, deg8)
zone8 = np.zeros((12, 34), dtype=bool)
zone8[:, 11:20] = True


def stub8(p):
    return {"x": p[1], "y": p[0], "orig_arc_id": int(amap8[p])}


fp = skel_utils.find_path_via_zone(skel8, amap8, zone8,
                                   stub8((5, 5)), stub8((5, 25)), pad=8)
check("shared_then_split_tie_pending",
      fp["alt_route"] and not fp["ok"],
      "arcs=%s alt_len=%s" % (fp["path_arc_ids"], fp["alt_len_px"]))

# 18f. 竞争路线在窗口边缘：双股贴区下界、pad 取小 → 仍检出
zone_e2 = np.zeros((12, 34), dtype=bool)
zone_e2[2:9, 12:19] = True
fp = skel_utils.find_path_via_zone(skel0e, amap0e, zone_e2,
                                   stub_dict_e((5, 11)),
                                   stub_dict_e((5, 19)), pad=1)
check("competitor_at_window_edge",
      fp["alt_route"] and not fp["ok"],
      "reason=%s alt_len=%s" % (fp["reason"], fp["alt_len_px"]))

# 19. GPT 第三轮复核 P0-2：弦线简化三判据（垂距+长弦比+投影单调）
# 19a. 直线：三判据达标
ok, m, why = skel_utils.chord_simplify_ok(
    [(5, x) for x in range(20)], 3.0, 1.15, 2.0, 8.0)
check("chord_ok_straight", ok and m["len_ratio"] == 1.0
      and m["proj_backtrack_px"] == 0.0, why)
# 19b. 轻微弧线（垂距 2、长弦比小）→ 可简化
arc2 = [(5 + int(round(2 * np.sin(np.pi * i / 19))), i)
        for i in range(20)]
ok, m, why = skel_utils.chord_simplify_ok(arc2, 3.0, 1.15, 2.0, 8.0)
check("chord_ok_slight_arc", ok, "dev=%.2f ratio=%.3f %s"
      % (m["max_dev_px"], m["len_ratio"], why))
# 19c. 回折路径（探针同型：垂距 0、长弦比 1.6、投影回退）→ 禁
fold = [(5, x) for x in range(2, 13)] + [(5, x) for x in range(11, 5, -1)] \
    + [(5, x) for x in range(7, 23)]
ok, m, why = skel_utils.chord_simplify_ok(fold, 3.0, 1.15, 2.0, 8.0)
check("chord_no_fold", not ok and m["max_dev_px"] == 0.0
      and m["len_ratio"] > 1.15 and m["proj_backtrack_px"] > 2.0,
      "ratio=%.2f back=%.1f %s" % (m["len_ratio"],
                                   m["proj_backtrack_px"], why))
# 19d. 长绕行（垂距大）→ 禁
ok, m, why = skel_utils.chord_simplify_ok(arc_path, 3.0, 1.15, 2.0, 8.0)
check("chord_no_long_detour", not ok and m["max_dev_px"] > 3.0, why)
# 19e. 环路（重复点）与弦长过短 → 禁
loop = [(5, x) for x in range(10)] + [(5, x) for x in range(8, -1, -1)]
ok, m, why = skel_utils.chord_simplify_ok(loop, 3.0, 1.15, 2.0, 8.0)
check("chord_no_loop", not ok and m["has_repeat"], why)
ok, m, why = skel_utils.chord_simplify_ok(
    [(5, 0), (5, 3)], 3.0, 1.15, 2.0, 8.0)
check("chord_no_short", not ok, why)

print("\n%s（%d 项失败）" % ("全部通过" if not FAIL else "有失败", len(FAIL)))
sys.exit(1 if FAIL else 0)
