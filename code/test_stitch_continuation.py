# -*- coding: utf-8 -*-
"""stitch_pilot BX 接续与节点整改测试（GPT R55 第二轮复核 R1+R3
+ GPT a0cf9ff 独立复核 P0-1/P1-1/P1-3）。

覆盖：
- T1 折线最近投影：段内投影/端点外投影/弧长位置/切线；
- T2 节点 compatible 三类反例：位置近尺寸异拒、尺寸似位置超限拒、
  全过才 compatible（逐项阈值输出）；
- T3 BX 关联弧端点：端点处 BX 关联对端、远处 BX 无关联；
- T4 BX 接续三段式 + 平行线负样本：对侧穿过弧建接续、平行邻线
  不误接、重合 BX 建接续、同全局弧记 duplicate 不建边；
- T5 CZ07 几何真值回归（读 qa/stitch_pilot/stitch_result_14tiles_baseline.json）：
  虚拟节点/子段切分、子段顺序与端点连续、方向一致、重叠覆盖
  长度不重复累计、每子段只消费一次、平行邻线不混入；
- T6 节点挂弧：超最大关联距离 unattached 不强挂（结果 JSON 核对）；
- T7 接续边位置感知去重：同弧对同位置合并、同对异位置保留两条、
  状态取弱者；
- T8 segment 切分合成测试：虚拟节点、区间相接、总长不重复累计、
  合并顶点度数、重叠长度；
- T15 跨 BX 全局冲突裁决（GPT 第三轮 P1-4）：多 BX 争抢同一端点
  降级、不同位置真实多接入不互斥、同位置内部竞争降级、一正确
  一错误保守全降+证据排序、降级后 segment 拓扑不消费、CZ07
  回归（冲突组 2、降级 0、CE005/CE006 仍 probable）；
- T16 审查 Y-1/G-1 探针：一边两端各被抢 → conflict_group_ids
  两组齐全、global_conflict 回指同步；invalid 附着跳过不崩。
- T23 冲突组审计字段（GPT P1-4 全面复核 P1-2）：BX/tile 对/局部
  弧观测/附着坐标/竞争侧来源/supporting、组级 bx_ids/tile_pairs、
  三边链式共享 CE、端点与内部相邻边界、输入顺序不变性；
- T24 overlap 回折/跳变保护（P1-4）：U 形回折、自接近双线跳臂、
  同段多次投影、跨折点不误拆、垂直交叉切向拒绝、45° 阶梯不误拒，
  均与已知真值区间/长度逐点比较；
- T25 端到端几何断言（P1-5，真实 JSON+回绘图）：序列几何连续、
  长度守恒、同弧子段区间覆盖、ambiguous 交点隔离、序列只消费
  topology probable 的 CE、canonical 消费总长守恒、CE 回指完整、
  JSON↔回绘图几何一致（断言查图结构与路径几何，不只计数）。
- T26 P0-A 按覆盖区间消费（GPT 32de1444 复核）：96% 覆盖留尾段
  只消费区间内、尾段入序列且并集长正确；90% 覆盖判 partial
  不整弧消费；双侧尾段；CE 附着尾段不被消费门阻断。
- T27 P0-B 端点入射迁移：第三弧经 CJ 切段迁入 canonical 顶点
  （度数/序列连通/长度）；交点 ambiguous 时整条关系降级
  blocked 不消费。
- T28 overlap 歧义门：折返触发 ambiguity 且覆盖超阈值时不生成
  canonical_consumed（端到端）；无歧义对照正常消费。
运行：python3 code/test_stitch_continuation.py
（本地依赖目录缺省取项目上级 .pylibs，可用环境变量
HARNESS_LOCAL_LIBS 指定；Windows 按 requirements.txt 安装。）
"""
import json
import math
import os
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import config  # noqa: E402
import stitch_pilot as sp  # noqa: E402

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def mk_arc(oid, tile, pts, tang_a=(0, 1), tang_b=(0, -1)):
    return {"observation_id": oid, "tile": tile,
            "points_drawing": [list(p) for p in pts],
            "tangent_a_px": list(tang_a), "tangent_b_px": list(tang_b),
            "length_px": int(sp.polyline_length_px([list(p) for p in pts])),
            "bbox_drawing": [min(p[0] for p in pts), min(p[1] for p in pts),
                             max(p[0] for p in pts), max(p[1] for p in pts)]}


def mk_bx(oid, tile, pt, tang=(0, -1)):
    return {"observation_id": oid, "tile": tile, "drawing": list(pt),
            "tangent_drawing": list(tang)}


# ---------- T1 折线投影 ----------
pts = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]
pr = sp.project_point_to_polyline([5.0, 3.0], pts)
check("T1 段内投影段号/距离", pr["segment_index"] == 0
      and abs(pr["dist_units"] - 3.0) < 1e-9
      and abs(pr["projection"][0] - 5.0) < 1e-9)
check("T1 弧长位置(px)", abs(pr["arc_length_pos_px"] - 5 * sp.PPU) < 1e-6)
pr2 = sp.project_point_to_polyline([13.0, 13.0], pts)
check("T1 端点外投影落端点", pr2["segment_index"] == 1 and pr2["t"] == 1.0
      and abs(pr2["dist_units"] - math.hypot(3, 3)) < 1e-9)
check("T1 切线方向", abs(pr2["tangent_drawing"][1] - 1.0) < 1e-9)
check("T1 远点距离>挂弧上限",
      sp.project_point_to_polyline([100.0, 100.0], pts)["dist_units"]
      > config.STITCH_NODE_ATTACH_MAX_UNITS)

# ---------- T2 节点 compatible 反例 ----------
def mk_node(x, y, r, cov):
    return {"drawing": [x, y], "r_px": r, "coverage": cov}


ev = sp.node_pair_evidence(mk_node(0, 0, 20, 0.5), mk_node(0.5, 0, 35, 0.5))
check("T2 位置近尺寸异拒", not ev["compatible"]
      and any("半径差" in f for f in ev["fail_reasons"]))
ev = sp.node_pair_evidence(mk_node(0, 0, 20, 0.5), mk_node(10, 0, 20, 0.5))
check("T2 尺寸似位置超限拒", not ev["compatible"]
      and any("中心距离" in f for f in ev["fail_reasons"])
      and ev["dist_units"] <= config.STITCH_NODE_RECALL_TOL_UNITS)
ev = sp.node_pair_evidence(mk_node(0, 0, 20, 0.5), mk_node(1, 0, 21, 0.55))
check("T2 全过才 compatible", ev["compatible"] and not ev["fail_reasons"])
check("T2 逐项阈值输出", ev["dist_max_units"]
      == config.STITCH_NODE_COMPAT_DIST_MAX_UNITS
      and "r_diff_max_px" in ev and "coverage_diff_max" in ev)

# ---------- T3 BX 关联 ----------
arc_a = mk_arc("r:A:ARC1", "A", [(100, 0), (100, 50)])
bx1 = mk_bx("r:A:BX1", "A", (100, 50))
bx2 = mk_bx("r:A:BX2", "A", (100, 90))
assoc = sp.associate_bx([bx1, bx2], [arc_a])
check("T3 BX 关联对端", assoc["r:A:BX1"]["arc"] is arc_a
      and assoc["r:A:BX1"]["end"] == "b"
      and assoc["r:A:BX1"]["endpoint_to_bx_dist_units"] == 0.0)
check("T3 远处 BX 无关联", assoc["r:A:BX2"]["arc"] is None)

# ---------- T4 接续三段式 + 平行负样本 ----------
# A 块竖线 x=100 y0-50（BX 在南端 (100,50)）；B 块同线 x=100 y40-90
# 穿过 BX 点，另有平行邻线 x=105 y40-90；C 块在 (100,50) 有重合 BX
# 与端点弧；D 块弧与 A 弧同全局弧（重复观测）。
arc_b = mk_arc("r:B:ARC1", "B", [(100, 40), (100, 90)])
arc_par = mk_arc("r:B:ARC2", "B", [(105, 40), (105, 90)])
arc_c = mk_arc("r:C:ARC1", "C", [(100, 50), (100, 80)])
arc_d = mk_arc("r:D:ARC1", "D", [(100, 0), (100, 50)])
bx_c = mk_bx("r:C:BX1", "C", (100, 50))
bx_d = mk_bx("r:D:BX1", "D", (100, 50))
all_arcs = [arc_a, arc_b, arc_par, arc_c, arc_d]
all_bx = [bx1, bx_c, bx_d]
assoc_all = sp.associate_bx(all_bx, all_arcs)
arc_to_global = {"r:A:ARC1": "GA1", "r:B:ARC1": "GB1", "r:B:ARC2": "GB2",
                 "r:C:ARC1": "GC1", "r:D:ARC1": "GA1"}
bboxes = {"A": [0, 0, 200, 50], "B": [0, 40, 200, 90],
          "C": [0, 50, 200, 100], "D": [0, 0, 200, 50]}
gap = {"GA1": arc_a["points_drawing"], "GB1": arc_b["points_drawing"],
       "GB2": arc_par["points_drawing"], "GC1": arc_c["points_drawing"]}
edges, records, _cg4 = sp.bx_continuation_candidates(
    all_bx, all_arcs, assoc_all, arc_to_global, bboxes, gap)
pairs = {tuple(sorted([e["global_arc_a"], e["global_arc_b"]])): e
         for e in edges}
check("T4 穿过弧建接续", ("GA1", "GB1") in pairs)
check("T4 平行邻线不误接", ("GA1", "GB2") not in pairs
      and ("GB1", "GB2") not in pairs)
check("T4 重合 BX 建接续", ("GA1", "GC1") in pairs
      and pairs[("GA1", "GC1")]["kind"] == "coincident_bx")
rec_a = [r for r in records if r["bx_a"] == "r:A:BX1"][0]
check("T4 同全局弧记 duplicate 不建边",
      any(c.get("outcome") == "duplicate_covered"
          for c in rec_a["candidates"])
      and all(e["global_arc_a"] != e["global_arc_b"] for e in edges))
check("T4 接续边证据齐", all(
    e["dist_units"] is not None and e["bx_tangent_diff_deg"] is not None
    and e["endpoint_a_to_bx_dist_units"] is not None for e in edges))

# ---------- T5 CZ07 几何真值回归（结果 JSON，GPT a0cf9ff P0-1/P1-4）----------
res = json.loads((_PROJECT_ROOT / config.STITCH_RESULT_14TILES_BASELINE_REL)
                 .read_text(encoding="utf-8"))
cz_ids = set()
cz_by_src = {}
for ga in res["global_arcs"]:
    src = " ".join(ga["source_observations"])
    for key in ("T2_r03_c03:ARC001", "T2_r02_c02:ARC112", "tileA:ARC102",
                "T_r02_c03:ARC036"):
        if key in src:
            cz_ids.add(ga["global_arc_id"])
            cz_by_src[key] = ga
check("T5 CZ07 四段全局弧齐（扩块后含全长单观测弧）", len(cz_ids) == 4)
ga_long = cz_by_src["T2_r03_c03:ARC001"]   # 整段竖线（包含 GA165）
ga_stub = cz_by_src["T2_r02_c02:ARC112"]   # 内部 58px 重复段
ga_top = cz_by_src["tileA:ARC102"]         # 与整段部分重叠
ga_full = cz_by_src["T_r02_c03:ARC036"]    # 扩块新观测：全长单弧 1654px
segs = res["arc_segments"]
segs_of = {gid: sorted([s for s in segs if s["global_arc_id"] == gid],
                       key=lambda s: s["interval_px"][0])
           for gid in cz_ids}
vjs = [v for v in res["virtual_junctions"]
       if v["global_arc_id"] in cz_ids]
# 扩块后 CZ07 接续边因全长弧构成竞争解释降 candidate（冲突组），
# candidate 不进拓扑 → CZ07 弧上无虚拟节点；竖线连续性由全长
# 单观测弧直接给出（1654px = 旧三弧并集），不再靠接续拼链。
check("T5 CZ07 无虚拟节点（接续边 candidate 不进拓扑）", vjs == [])
# Q9 已定（2026-12-05）：眼圈节点是分段点，GA368/GA369 各被
# 眼圈切点（GN011/GN012）切成 2 子段；无内部接续切分不变。
check("T5 子段切分：GA368/GA369 各 2 子段（眼圈分段点切段，Q9）、余各 1 子段",
      len(segs_of[ga_long["global_arc_id"]]) == 2
      and len(segs_of[ga_full["global_arc_id"]]) == 2
      and len(segs_of[ga_stub["global_arc_id"]]) == 1
      and len(segs_of[ga_top["global_arc_id"]]) == 1
      and segs_of[ga_full["global_arc_id"]][0]["end_vertex"] == "GN012"
      and segs_of[ga_long["global_arc_id"]][0]["end_vertex"] == "GN011")


def _pt_dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


# 全长弧连续性：两子段（眼圈 GN012 切分，Q9）连续覆盖竖线
# 全程 y 458~664.8（合计 1654px，区间首尾相接），旧整段/重复
# 段弧被其 canonical 覆盖（见下消费断言）
full_segs = segs_of[ga_full["global_arc_id"]]
full_seg = full_segs[0]
full_ys = [p[1] for s in full_segs for p in s["points_drawing"]]
check("T5 全长弧两子段连续覆盖竖线全程（合计1654px，Q9切段）",
      abs(sum(s["interval_px"][1] - s["interval_px"][0]
              for s in full_segs) - 1654) <= 8
      and full_segs[0]["interval_px"][1] == full_segs[1]["interval_px"][0]
      and abs(min(full_ys) - 458.0) <= 1.0
      and abs(max(full_ys) - 664.8) <= 1.0)
stub_seg = segs_of[ga_stub["global_arc_id"]][0]
long_seg = segs_of[ga_long["global_arc_id"]][0]
# 方向：全长弧与重复段方向一致（同为竖线）
def _dir(pts):
    dx = pts[-1][0] - pts[0][0]
    dy = pts[-1][1] - pts[0][1]
    n = math.hypot(dx, dy)
    return [dx / n, dy / n]


ang = sp.angle_deg(_dir(full_seg["points_drawing"]),
                   _dir(stub_seg["points_drawing"]))
check("T5 子段方向一致（切线差<5度）", ang is not None and ang < 5)
# 重叠覆盖：接续边重叠长度（重复段全含/上段部分重叠）
ce_by_pair = {tuple(sorted([e["global_arc_a"], e["global_arc_b"]])): e
              for e in res["continuation_edges"]}
e_stub = ce_by_pair[tuple(sorted([ga_stub["global_arc_id"],
                                  ga_long["global_arc_id"]]))]
e_top = ce_by_pair[tuple(sorted([ga_long["global_arc_id"],
                                 ga_top["global_arc_id"]]))]
# 扩块后全长弧与旧拼链构成竞争解释：两条 CZ07 接续边降
# candidate 并登记冲突组（不强选），证据（距离/切线）仍在
check("T5 两条 CZ07 接续边 candidate 且在冲突组（竞争解释不强选）",
      e_stub["status"] == "candidate" and e_top["status"] == "candidate"
      and e_stub.get("conflict_group_ids")
      and e_top.get("conflict_group_ids"))
check("T5 重复段重叠≈其全长（被整段弧包含，几何口径）",
      abs(e_stub["overlap"]["overlap_length_px_on_a"]
          - ga_stub["length_px_geom"]) <= 8
      and abs(e_stub["overlap"]["overlap_length_px_on_b"]
              - ga_stub["length_px_geom"]) <= 8)
check("T5 上段重叠≈321px（y 553.75~593.875）",
      abs(e_top["overlap"]["overlap_length_px_on_a"] - 321) <= 16
      and abs(e_top["overlap"]["overlap_length_px_on_b"] - 321) <= 16)
# 不重复累计：旧三弧并集覆盖长度 = 总长 - 重叠；且与全长弧
# 单观测长度一致（1654px，扩块后同一物理竖线的两种解释对得上）
ys = []
for ga in (ga_long, ga_stub, ga_top):
    ys += [p[1] for p in ga["points_drawing"]]
union_px = (max(ys) - min(ys)) * sp.PPU
sum_len = sum(ga["length_px_geom"] for ga in (ga_long, ga_stub, ga_top))
ovl = (e_stub["overlap"]["overlap_length_px_on_a"]
       + e_top["overlap"]["overlap_length_px_on_a"])
check("T5 并集覆盖不重复累计（总长-重叠≈并集）",
      abs(sum_len - ovl - union_px) <= 24)
check("T5 全长弧长度≈旧三弧并集（两种解释一致）",
      abs(ga_full["length_px_geom"] - union_px) <= 24)
# 每子段只消费一次（P0-2 后：被 canonical 覆盖子段不进序列，
# 其余子段恰消费一次）
all_seg_ids = [s for sq in res["path_sequences"] for s in sq["segment_ids"]]
consumed_ids = {s["segment_id"] for s in segs if s.get("canonical_consumed")}
check("T5 每子段只消费一次（被覆盖子段除外）",
      len(all_seg_ids) == len(set(all_seg_ids))
      == len(segs) - len(consumed_ids)
      and not (consumed_ids & set(all_seg_ids)))
# 同弧子段同序列；CZ07 序列不 confirmed；平行邻线不混入
seq_of = {}
for sq in res["path_sequences"]:
    for s in sq["segment_ids"]:
        seq_of[s] = sq
check("T5 全长弧两子段同序列（合计1654px，Q9切段后仍一序列）、上段弧子段单独成序列",
      seq_of[full_seg["segment_id"]]["segment_ids"]
      == [s["segment_id"] for s in full_segs]
      and abs(seq_of[full_seg["segment_id"]]["length_px"] - 1654) <= 8
      and len({seq_of[s["segment_id"]]["sequence_id"]
               for s in segs_of[ga_top["global_arc_id"]]}) == 1)
check("T5 CZ07 序列不 confirmed 且有证据链", all(
    seq_of[s["segment_id"]]["sequence_status"] != "confirmed"
    and len(seq_of[s["segment_id"]]["evidence_chain"]) >= 3
    for gid in cz_ids for s in segs_of[gid]
    if not s.get("canonical_consumed")))
check("T5 CZ07 重复段子段被 canonical 消费（不入序列、区间映射在）",
      stub_seg.get("canonical_consumed") is True
      and stub_seg["canonical_arc"] == ga_long["global_arc_id"]
      and stub_seg["canonical_interval_px"] == [420.0, 477.0]
      and stub_seg["segment_id"] not in seq_of)
long_segs = segs_of[ga_long["global_arc_id"]]
check("T5 CZ07 整段弧两子段被全长弧 canonical 消费（区间并集[567,1654]，Q9切段）",
      all(s.get("canonical_consumed") is True
          and s["canonical_arc"] == ga_full["global_arc_id"]
          and s["segment_id"] not in seq_of for s in long_segs)
      and long_segs[0]["canonical_interval_px"][0] == 567.0
      and long_segs[-1]["canonical_interval_px"][1] == 1654.0
      and long_segs[0]["canonical_interval_px"][1]
      == long_segs[1]["canonical_interval_px"][0])
par_ids = {ga["global_arc_id"] for ga in res["global_arcs"]
           if all(26510 <= p[0] <= 26514 for p in ga["points_drawing"])}
check("T5 平行邻线（x≈26512）不与 CZ07 同序列/接续",
      par_ids and all(
          not (cz_ids & set(sq["global_arc_ids"])
               and par_ids & set(sq["global_arc_ids"]))
          for sq in res["path_sequences"])
      and all(not (cz_ids & {e["global_arc_a"], e["global_arc_b"]}
                   and par_ids & {e["global_arc_a"], e["global_arc_b"]})
              for e in res["continuation_edges"]))
check("T5 全局无 confirmed 序列",
      all(s["sequence_status"] != "confirmed"
          for s in res["path_sequences"]))
check("T5 接续边 confirmed=0",
      all(e["status"] in ("probable", "candidate")
          for e in res["continuation_edges"]))
check("T6 超限节点 unattached 不强挂", all(
    (n["attach_status"] == "attached"
     and n["min_dist_units"] <= n["max_attach_units"]
     and n["attached_global_arc"] is not None
     and "projection_point" in n and "segment_index" in n)
    or (n["attach_status"] == "unattached"
        and n["min_dist_units"] > n["max_attach_units"]
        and n["attached_global_arc"] is None)
    for n in res["node_attach"]))

# ---------- T7 接续边位置感知去重（GPT a0cf9ff 复核 P1-1）----------
def mk_edge(bx_a, ga, gb, status, dist, pos_a, pos_b):
    return {"bx_a": bx_a, "bx_b": None, "kind": "through_arc",
            "global_arc_a": ga, "global_arc_b": gb, "status": status,
            "status_reason": "r", "dist_units": dist, "supporting": [],
            "attachment_a_global": {"arc_length_pos_px": pos_a,
                                    "end": "b"},
            "attachment_b_global": {"arc_length_pos_px": pos_b,
                                    "end": "interior"}}


merged = sp._merge_continuation_edges([
    mk_edge("tileA:BX4", "GA060", "GA067", "candidate", 1.5, 100.0, 200.0),
    mk_edge("T2:BX1", "GA067", "GA060", "candidate", 0.8, 205.0, 105.0),
    mk_edge("tileA:BX9", "GA100", "GA101", "probable", 0.3, 50.0, 60.0),
    mk_edge("T2:BX9", "GA101", "GA100", "candidate", 0.4, 62.0, 52.0),
    mk_edge("tileA:BX7", "GA060", "GA067", "candidate", 0.9, 500.0, 600.0),
])
check("T7 同弧对同位置合并、同对异位置保留两条", len(merged) == 3)
m67 = [e for e in merged
       if {e["global_arc_a"], e["global_arc_b"]} == {"GA060", "GA067"}]
check("T7 同弧对两位置出两条 relation", len(m67) == 2)
m67a = [e for e in m67 if e["dist_units"] == 0.8][0]
check("T7 主边取距离最小、后到者入 supporting",
      len(m67a["supporting"]) == 1
      and m67a["supporting"][0]["bx_a"] == "tileA:BX4")
m100 = [e for e in merged
        if {e["global_arc_a"], e["global_arc_b"]} == {"GA100", "GA101"}][0]
check("T7 状态不一致取弱者并注明",
      m100["status"] == "candidate" and "取弱者" in m100["status_reason"])

# ---------- T8 segment 切分与虚拟节点（合成，GPT a0cf9ff P0-1）----------
def mk_ga(gid, pts, ja, jb):
    return {"global_arc_id": gid, "points_drawing": [list(p) for p in pts],
            "rep_observation": "r:X:" + gid,
            "end_a_global_junction": ja, "end_b_global_junction": jb,
            "merge_status": "probable_match"}


def mk_ce(cid, ga, gb, end_a, pos_a, end_b, pos_b):
    return {"continuation_id": cid, "status": "probable",
            "global_arc_a": ga, "global_arc_b": gb, "bx_a": "r:X:BX" + cid,
            "bx_tangent_diff_deg": 0.0, "arc_tangent_diff_deg": 0.0,
            "attachment_a_global": {"arc_length_pos_px": pos_a,
                                    "end": end_a},
            "attachment_b_global": {"arc_length_pos_px": pos_b,
                                    "end": end_b}}


# GA1 竖线 y0~100；GA2 y40~60（全含于 GA1）；GA3 y80~140（与 GA1 重叠 20）
gas = [mk_ga("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
       mk_ga("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4"),
       mk_ga("GA3", [(0, 80), (0, 140)], "GJ5", "GJ6")]
gjs = [{"global_junction_id": "GJ%d" % i} for i in range(1, 7)]
ces = [mk_ce("CE1", "GA2", "GA1", "b", 160.0, "interior", 320.0),
       mk_ce("CE2", "GA1", "GA3", "b", 800.0, "interior", 160.0)]
topo = sp.build_segment_topology(gas, gjs, ces)
vjs8 = topo["virtual_junctions"]
segs8 = topo["arc_segments"]
check("T8 虚拟节点 2 个（GA1/GA3 各一）", len(vjs8) == 2
      and {v["global_arc_id"] for v in vjs8} == {"GA1", "GA3"})
s_ga1 = sorted([s for s in segs8 if s["global_arc_id"] == "GA1"],
               key=lambda s: s["interval_px"][0])
check("T8 GA1 切两段且区间相接",
      len(s_ga1) == 2 and s_ga1[0]["interval_px"] == [0.0, 320.0]
      and s_ga1[1]["interval_px"] == [320.0, 800.0]
      and s_ga1[0]["end_vertex"] == s_ga1[1]["start_vertex"]
      and s_ga1[0]["end_vertex"].startswith("VJ"))
check("T8 子段总长=弧长（不重复累计）", all(
    abs(sum(s["length_px"] for s in segs8 if s["global_arc_id"] == gid)
        - sp.polyline_length_px(
            [g for g in gas if g["global_arc_id"] == gid][0]
            ["points_drawing"])) < 0.2
    for gid in ("GA1", "GA2", "GA3")))
check("T8 合并顶点度数 3（子段前后+接入段）", all(
    topo["vertex_degree"][v["traversal_vertex"]] == 3
    for v in vjs8) if all("traversal_vertex" in v for v in vjs8) else
    all(topo["vertex_degree"][tv] == 3
        for tv, mem in topo["vertex_members"].items()
        if any(m.startswith("VJ") for m in mem)))
check("T8 接续边重叠：全含段 160px/部分重叠 160px",
      abs(ces[0]["overlap"]["overlap_length_px_on_b"] - 160) <= 8
      and abs(ces[1]["overlap"]["overlap_length_px_on_a"] - 160) <= 8)

# ---------- T9 BX 唯一性计数真容差聚类（审查 Y-1）----------
def mk_cand(bx, ga, gb, pos_a, pos_b, dist=0.1, fail=None):
    return {"bx_a": bx, "bx_b": None, "kind": "through_arc",
            "global_arc_a": ga, "global_arc_b": gb,
            "dist_units": dist, "fail_reasons": fail or [],
            "attachment_a_global": {"arc_length_pos_px": pos_a,
                                    "end": "b"},
            "attachment_b_global": {"arc_length_pos_px": pos_b,
                                    "end": "interior"}}


def _statuses(cands):
    sp._bx_candidate_status(cands)
    return [c["status"] for c in cands]


check("T9 位置差10px跨桶边界判同位置（probable）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 100.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 110.0, 200.0)])
      == ["probable", "probable"])
check("T9 位置差15px判同位置（probable）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 8.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 23.0, 200.0)])
      == ["probable", "probable"])
check("T9 位置差16px（=容差）判同位置（probable）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 16.0, 200.0)])
      == ["probable", "probable"])
check("T9 位置差17px（>容差）判竞争（candidate）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 17.0, 200.0)])
      == ["candidate", "candidate"])
check("T9 位置差40px判竞争（candidate）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 40.0, 200.0)])
      == ["candidate", "candidate"])
check("T9 不同弧对判竞争（candidate）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA3", 0.0, 200.0)])
      == ["candidate", "candidate"])
check("T9 失败候选不计入唯一性（probable+rejected）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA3", 0.0, 200.0,
                         fail=["切线差超限"])])
      == ["probable", "rejected"])
check("T9 三候选链式位置（0/10/20px）与代表比不链式并簇（candidate）",
      _statuses([mk_cand("BX1", "GA1", "GA2", 0.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 10.0, 200.0),
                 mk_cand("BX1", "GA1", "GA2", 20.0, 200.0)])
      == ["candidate", "candidate", "candidate"])

# ---------- T10 polyline_overlap 多区间真实覆盖长度（GPT 第三轮 P0-2）----------
# 两分离重叠区中间空白：pa 沿 x 轴 0~100；pb 与 pa 共线两段
# （0~20 与 60~80），中间 20~60 无 pb。旧法 span=80 会把空隙算进
# 覆盖长度；新法真实长度=40（20+20 单位 *PPU）。
pa10 = [[0.0, 0.0], [100.0, 0.0]]
pb10 = [[0.0, 0.0], [20.0, 0.0], [20.0, 5.0], [60.0, 5.0],
        [60.0, 0.0], [80.0, 0.0]]
ov10 = sp.polyline_overlap(pa10, pb10)
check("T10 两分离重叠区：区间列表 2 个",
      len(ov10["intervals_on_a_px"]) == 2)
check("T10 两分离重叠区：真实长度≈40单位*PPU（空隙不计）",
      abs(ov10["overlap_length_px_on_a"] - 40 * sp.PPU) <= 4 * sp.PPU)
check("T10 两分离重叠区：span≈80单位*PPU 与 length 分开",
      abs(ov10["overlap_span_px_on_a"] - 80 * sp.PPU) <= 4 * sp.PPU
      and ov10["overlap_span_px_on_a"] > ov10["overlap_length_px_on_a"])
# 反向重叠：pb 方向相反
ov10r = sp.polyline_overlap(pa10, [[100.0, 0.0], [0.0, 0.0]])
check("T10 反向重叠：全长覆盖",
      abs(ov10r["overlap_length_px_on_a"] - 100 * sp.PPU) <= 4 * sp.PPU
      and len(ov10r["intervals_on_a_px"]) == 1)
# 局部包含：pb 完全在 pa 内（30~50）
ov10c = sp.polyline_overlap(pa10, [[30.0, 0.0], [50.0, 0.0]])
check("T10 局部包含：覆盖长度≈20单位*PPU、区间在 pa 内",
      abs(ov10c["overlap_length_px_on_a"] - 20 * sp.PPU) <= 4 * sp.PPU
      and abs(ov10c["intervals_on_a_px"][0][0] - 30 * sp.PPU) <= 4 * sp.PPU)
# 近似平行超容差：平行线距 10 单位（80px）远超 tol 3px
ov10p = sp.polyline_overlap(pa10, [[0.0, 10.0], [100.0, 10.0]])
check("T10 近似平行超容差：无覆盖",
      ov10p["overlap_length_px_on_a"] == 0.0
      and ov10p["intervals_on_a_px"] == []
      and ov10p["interval_on_a_px"] is None)

# ---------- T11 VJ 聚类 complete-link（GPT 第三轮 P1-1）----------
def _clus(pos_list, snap=16):
    return [[p for p, _ in c] for c in sp._vj_position_clusters(
        [(float(p), None) for p in pos_list], snap)]


check("T11 0/15/30 snap16 不链式并簇（[0,15]+[30]）",
      _clus([0, 15, 30]) == [[0.0, 15.0], [30.0]])
check("T11 0/10/20 snap16 不链式并簇（[0,10]+[20]）",
      _clus([0, 10, 20]) == [[0.0, 10.0], [20.0]])
check("T11 0/16/32 snap16 边界（[0,16]+[32]）",
      _clus([0, 16, 32]) == [[0.0, 16.0], [32.0]])
check("T11 簇内最大差<=snap 全量", all(
    max(c) - min(c) <= 16 for c in _clus([0, 8, 15, 31, 47, 48, 63])))
check("T11 输入乱序结果同（排序后聚类）",
      _clus([30, 0, 15]) == [[0.0, 15.0], [30.0]])

# ---------- T12 attach_global 无效输入（GPT 第三轮 P1-3）----------
att = sp.attach_global([0.0, 0.0], [])
check("T12 空折线 invalid", att["valid"] is False and att["end"] is None
      and att["fail_reason"])
att = sp.attach_global([0.0, 0.0], [[1.0, 1.0]])
check("T12 单点折线 invalid", att["valid"] is False and att["end"] is None)
att = sp.attach_global([0.0, 0.0], [[0.0, 0.0], [float("nan"), 1.0]])
check("T12 非有限坐标 invalid", att["valid"] is False
      and "非有限" in att["fail_reason"])
att = sp.attach_global([float("inf"), 0.0], [[0.0, 0.0], [10.0, 0.0]])
check("T12 附着点非有限 invalid", att["valid"] is False)
att = sp.attach_global([5.0, 1.0], [[0.0, 0.0], [10.0, 0.0]])
check("T12 正常投影 valid+interior", att["valid"] is True
      and att["end"] == "interior"
      and abs(att["arc_length_pos_px"] - 5 * sp.PPU) < 1e-6)
att = sp.attach_global([0.5, 0.0], [[0.0, 0.0], [10.0, 0.0]])
check("T12 端点吸附 valid+end a", att["valid"] is True
      and att["end"] == "a" and att["arc_length_pos_px"] == 0.0)

# ---------- T13 CZ07 关系输出（GPT 第三轮 P0-1，结果 JSON）----------
rels = {(r["global_arc_a"], r["global_arc_b"]): r
        for r in res["arc_overlap_relations"]}
r_stub = rels[tuple(sorted([ga_stub["global_arc_id"],
                            ga_long["global_arc_id"]]))]
check("T13 GA165 输出 covered-by GA164 + canonical 映射",
      r_stub["relation"] == "covered_by"
      and r_stub["covered_arc"] == ga_stub["global_arc_id"]
      and r_stub["canonical_arc"] == ga_long["global_arc_id"]
      and r_stub["canonical_geometry"]["rep_observation"]
      == ga_long["rep_observation"]
      and r_stub["non_overlap_intervals_on_b_px"] == [])
r_top = rels[tuple(sorted([ga_long["global_arc_id"],
                           ga_top["global_arc_id"]]))]
check("T13 GA164/GA166 输出 partial_overlap 双侧区间",
      r_top["relation"] == "partial_overlap"
      and r_top["overlap_intervals_on_a_px"]
      and r_top["overlap_intervals_on_b_px"]
      and r_top["non_overlap_intervals_on_a_px"]
      and r_top["non_overlap_intervals_on_b_px"]
      and r_top["direction_correspondence"] == "same")
check("T13 长度三指标分开（单路径/并集/来源累计）",
      r_stub["lengths_px"]["single_path_length_px"]
      == ga_long["length_px_geom"]
      and abs(r_stub["lengths_px"]["geometric_union_length_px"]
              - ga_long["length_px_geom"]) <= 8
      and r_stub["lengths_px"]["source_observations_cumulative_length_px"]
      > r_stub["lengths_px"]["geometric_union_length_px"])
# VJ 切线证据全量（P1-2）
check("T13 VJ tangent_evidence 按 CE 全量输出",
      all(v["tangent_evidence"]["per_continuation"]
          and len(v["tangent_evidence"]["per_continuation"])
          == len(v["continuation_ids"])
          and v["tangent_evidence"]["direction_conflict"] is False
          for v in res["virtual_junctions"]))
check("T13 VJ 簇内最大位置差<=snap",
      all(v["cluster_max_pos_diff_px"] <= config.STITCH_VJ_END_SNAP_PX
          for v in res["virtual_junctions"]))

# ---------- T14 VJ 占位显式映射解析（审查 Y-1）----------
# 探针：同弧内部附着位置 [0,16,17]（snap=16）→ 簇 [[0,16],[17]]，
# 簇均值 8.0 与 17.0；附着 16.0 属第一簇，但距均值 17.0 仅 1.0、
# 距 8.0 为 8.0，旧「最近簇均值」解析会误配到第二簇 VJ。
# 修复后占位按聚类时记录的 (gid,pos,cid,side)->vj_id 显式映射解析。
gam = mk_ga("GAM", [(0, 0), (100, 0)], "GJ1", "GJ2")  # 长 800px
gstubs = [mk_ga("GA%d" % i, [(i * 10, 10), (i * 10, 20)],
                "GJ%d" % (2 * i + 1), "GJ%d" % (2 * i + 2))
          for i in (1, 2, 3)]
gjs14 = [{"global_junction_id": "GJ%d" % i} for i in range(1, 9)]
ces14 = [mk_ce("CE14a", "GA1", "GAM", "b", 80.0, "interior", 0.0),
         mk_ce("CE14b", "GA2", "GAM", "b", 80.0, "interior", 16.0),
         mk_ce("CE14c", "GA3", "GAM", "b", 80.0, "interior", 17.0)]
topo14 = sp.build_segment_topology([gam] + gstubs, gjs14, ces14)
vjs14 = [v for v in topo14["virtual_junctions"]
         if v["global_arc_id"] == "GAM"]
check("T14 [0,16,17] snap16 分两簇建两 VJ（均值 8.0/17.0）",
      len(vjs14) == 2
      and sorted(v["arc_length_pos_px"] for v in vjs14) == [8.0, 17.0])
vj_first = next(v for v in vjs14 if "CE14a" in v["continuation_ids"])
check("T14 附着 16.0 解析到第一簇 [0,16] 的 VJ（非最近均值 17.0）",
      topo14["edge_vertices"]["CE14b"][1]
      == vj_first["virtual_junction_id"]
      and ces14[1]["virtual_junction_id"]
      == vj_first["virtual_junction_id"]
      and "CE14b" in vj_first["continuation_ids"])
check("T14 附着 17.0 解析到第二簇 VJ（与 16.0 不同）",
      topo14["edge_vertices"]["CE14c"][1]
      != vj_first["virtual_junction_id"]
      and topo14["edge_vertices"]["CE14c"][1].startswith("VJ"))
check("T14 附着 0.0 与 16.0 同一遍历顶点（同簇并顶点）",
      topo14["edge_vertices"]["CE14a"][1]
      == topo14["edge_vertices"]["CE14b"][1])

# ---------- T15 跨 BX 全局冲突裁决（GPT 第三轮 P1-4）----------
def mk_ce15(cid, ga, end_a, pos_a, gb, end_b, pos_b, status="probable",
            dist=0.1, tang=0.0):
    return {"continuation_id": cid, "status": status,
            "status_reason": "r", "bx_a": "r:X:" + cid, "bx_b": None,
            "kind": "through_arc", "dist_units": dist,
            "bx_tangent_diff_deg": tang, "arc_tangent_diff_deg": tang,
            "global_arc_a": ga, "global_arc_b": gb,
            "attachment_a_global": {"valid": True, "end": end_a,
                                    "arc_length_pos_px": pos_a},
            "attachment_b_global": {"valid": True, "end": end_b,
                                    "arc_length_pos_px": pos_b}}


# ① 多 BX 争抢同一端点：两条 probable（各 BX 局部唯一）同抢 GA1 端 b
es = [mk_ce15("CEa", "GA1", "b", 800.0, "GA2", "a", 0.0),
      mk_ce15("CEb", "GA1", "b", 800.0, "GA3", "a", 0.0, dist=0.2)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T15 同端点多 BX 竞争：1 冲突组、probable 全降 candidate",
      len(cg) == 1 and cg[0]["attachment"]["attach_kind"] == "endpoint"
      and cg[0]["attachment"]["global_arc_id"] == "GA1"
      and all(e["status"] == "candidate" for e in es)
      and all(e.get("global_conflict", {}).get("downgraded_from")
              == "probable" for e in es)
      and all(e.get("conflict_group_ids") == [cg[0]["conflict_group_id"]]
              for e in es))
check("T15 冲突组输出齐（CE 列表/排序依据/原因/阈值版本）",
      set(cg[0]["continuation_ids"]) == {"CEa", "CEb"}
      and "dist_units" in cg[0]["ranking_basis"]
      and cg[0]["reason"] and cg[0]["decision"]
      and cg[0]["threshold_version"]["interior_pos_tol_px"]
      == config.STITCH_CONT_CONFLICT_POS_TOL_PX)
# ② 不同位置真实多接入：同弧内部 100/400px 两接入，不互斥
es = [mk_ce15("CEa", "GA2", "b", 160.0, "GA1", "interior", 100.0),
      mk_ce15("CEb", "GA3", "b", 160.0, "GA1", "interior", 400.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T15 不同位置真实多接入：无冲突、probable 保持",
      cg == [] and all(e["status"] == "probable" for e in es))
# ③ 同位置内部竞争：内部 100/110px（差 10<=tol）互斥降级
es = [mk_ce15("CEa", "GA2", "b", 160.0, "GA1", "interior", 100.0),
      mk_ce15("CEb", "GA3", "b", 160.0, "GA1", "interior", 110.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T15 同位置内部竞争：1 冲突组（interior）、全降 candidate",
      len(cg) == 1 and cg[0]["attachment"]["attach_kind"] == "interior"
      and all(e["status"] == "candidate" for e in es))
# ④ 一个正确一个错误：证据悬殊仍保守全降（无真值不强选），排序正确者在前
es = [mk_ce15("CEbad", "GA1", "b", 800.0, "GA3", "a", 0.0, dist=1.8,
              tang=24.0),
      mk_ce15("CEgood", "GA1", "b", 800.0, "GA2", "a", 0.0, dist=0.05,
              tang=0.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T15 一正确一错误：保守全降、证据排序正确者在前",
      len(cg) == 1 and all(e["status"] == "candidate" for e in es)
      and cg[0]["evidence_ranking"][0]["continuation_id"] == "CEgood"
      and cg[0]["evidence_ranking"][1]["continuation_id"] == "CEbad")
# ⑤ probable 与 candidate 同抢端点：probable 降、candidate 保持
es = [mk_ce15("CEa", "GA1", "b", 800.0, "GA2", "a", 0.0),
      mk_ce15("CEb", "GA1", "b", 800.0, "GA3", "a", 0.0,
              status="candidate")]
cg = sp.adjudicate_continuation_conflicts(es)
check("T15 probable+candidate 同端点：probable 降、candidate 保持",
      len(cg) == 1 and es[0]["status"] == "candidate"
      and "global_conflict" in es[0] and es[1]["status"] == "candidate"
      and "global_conflict" not in es[1])
# ⑥ 降级后 segment 拓扑不消费：同端点竞争降级 → 不建 VJ、不并顶点；
#    对照组（不同位置多接入 probable）正常建 VJ
gas15 = [mk_ga("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4"),
         mk_ga("GA3", [(0, 80), (0, 140)], "GJ5", "GJ6")]
gjs15 = [{"global_junction_id": "GJ%d" % i} for i in range(1, 7)]
es = [mk_ce15("CEx", "GA2", "b", 160.0, "GA1", "interior", 320.0),
      mk_ce15("CEy", "GA3", "b", 160.0, "GA1", "interior", 330.0)]
sp.adjudicate_continuation_conflicts(es)
topo15 = sp.build_segment_topology(gas15, gjs15, es)
check("T15 降级后拓扑不消费（无 VJ、无接续并顶点）",
      all(e["status"] == "candidate" for e in es)
      and topo15["virtual_junctions"] == []
      and topo15["edge_vertices"] == {})
es = [mk_ce15("CEx", "GA2", "b", 160.0, "GA1", "interior", 320.0),
      mk_ce15("CEy", "GA3", "b", 160.0, "GA1", "interior", 640.0)]
sp.adjudicate_continuation_conflicts(es)
topo15b = sp.build_segment_topology(gas15, gjs15, es)
check("T15 对照：不同位置 probable 正常建 VJ 进拓扑",
      all(e["status"] == "probable" for e in es)
      and len(topo15b["virtual_junctions"]) == 2)
# ⑦ 扩块后真实数据回归（结果 JSON）：冲突组 14、降级 0；
#    CZ07 两条接续边因全长弧竞争解释降 candidate 并入冲突组
cgs = res["continuation_conflict_groups"]
check("T15 真实数据冲突组 14、降级 0",
      len(cgs) == 14 and res["counts"]["continuation_conflict_groups"] == 14
      and res["counts"]["continuation_downgraded"] == 0)
check("T15 CZ07 两接续边 candidate 且各在冲突组（竞争解释不强选）",
      e_stub["status"] == "candidate" and e_top["status"] == "candidate"
      and any(e_stub["continuation_id"] in g["continuation_ids"]
              for g in cgs)
      and any(e_top["continuation_id"] in g["continuation_ids"]
              for g in cgs))
check("T15 冲突组每组>=2 边且成员全 candidate",
      all(len(g["continuation_ids"]) >= 2 for g in cgs)
      and all(next(e for e in res["continuation_edges"]
                   if e["continuation_id"] == cid)["status"] == "candidate"
              for g in cgs for cid in g["continuation_ids"]))

# ---------- T16 审查 Y-1/G-1 探针（GPT P1-4 自家审查）----------
# ① 一边两端各被抢：CE1 端 a 在 GA1 端 b 与 CE2 竞争、端 b 在
#    GA5 端 a 与 CE3 竞争 → CE1 同时属两冲突组，回指两组齐全
es = [mk_ce15("CE1", "GA1", "b", 800.0, "GA5", "a", 0.0),
      mk_ce15("CE2", "GA1", "b", 800.0, "GA2", "a", 0.0, dist=0.2),
      mk_ce15("CE3", "GA5", "a", 0.0, "GA3", "a", 0.0, dist=0.3)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T16 一边两端各被抢：2 冲突组、三边全降 candidate",
      len(cg) == 2
      and {g["conflict_group_id"]: set(g["continuation_ids"])
           for g in cg} == {"CG001": {"CE1", "CE2"},
                            "CG002": {"CE1", "CE3"}}
      and all(e["status"] == "candidate" for e in es))
check("T16 CE1 conflict_group_ids 两组齐全、global_conflict 同步",
      es[0]["conflict_group_ids"] == ["CG001", "CG002"]
      and es[0]["global_conflict"]["group_id"] == "CG001"
      and es[0]["global_conflict"]["group_ids"] == ["CG001", "CG002"]
      and es[1]["conflict_group_ids"] == ["CG001"]
      and es[2]["conflict_group_ids"] == ["CG002"])
# ② invalid 附着防御：两条 invalid 边（end/pos 均为 None）同弧
#    + 一条 valid 内部边 → 不崩、invalid 不建声明、无冲突组
def mk_ce16_invalid(cid, ga, gb):
    e = mk_ce15(cid, ga, None, None, gb, None, None)
    e["attachment_a_global"]["valid"] = False
    e["attachment_b_global"]["valid"] = False
    return e


es = [mk_ce16_invalid("CEbad1", "GA1", "GA2"),
      mk_ce16_invalid("CEbad2", "GA1", "GA3"),
      mk_ce15("CEok", "GA2", "b", 160.0, "GA1", "interior", 100.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T16 invalid 附着跳过不崩、valid 边 probable 保持",
      cg == [] and es[2]["status"] == "probable"
      and "conflict_group_ids" not in es[0]
      and "conflict_group_ids" not in es[1])

# ---------- T17 candidate VJ 不连接遍历（GPT P1-4 全面复核 P0-1）----------
# GA1 竖线 y0~100；GA2 y40~60 端 b 接 GA1 内部 320px。CE probable
# 但 bx 切线缺失 → VJ candidate → CE 拓扑消费降级：两侧子段不
# 并顶点、不进 seg_adj，阻断入 topology_blocked。对照组切线齐全
# 正常并顶点（合并顶点度数 3）。
gas17 = [mk_ga("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4")]
gjs17 = [{"global_junction_id": "GJ%d" % i} for i in range(1, 5)]
ce17 = mk_ce("CE17", "GA2", "GA1", "b", 160.0, "interior", 320.0)
ce17["bx_tangent_diff_deg"] = None  # 切线证据缺失
topo17 = sp.build_segment_topology(gas17, gjs17, [ce17])
vj17 = topo17["virtual_junctions"][0]
seg_ga2 = [s for s in topo17["arc_segments"]
           if s["global_arc_id"] == "GA2"][0]
segs_ga1 = [s for s in topo17["arc_segments"]
            if s["global_arc_id"] == "GA1"]
check("T17 切线缺失 VJ 降 candidate、CE 拓扑消费降级",
      vj17["status"] == "candidate"
      and ce17["topology_status"] == "candidate"
      and ce17["blocked_virtual_junction_ids"]
      == [vj17["virtual_junction_id"]])
check("T17 candidate VJ 不并顶点（GA2 端与 VJ 不同遍历顶点）",
      seg_ga2["end_traversal_vertex"] != segs_ga1[0]["end_traversal_vertex"]
      and all(seg_ga2["segment_id"] not in
              [n for n, _ in topo17["seg_adj"][s["segment_id"]]]
              for s in segs_ga1)
      and topo17["seg_adj"][seg_ga2["segment_id"]] == [])
check("T17 阻断入 topology_blocked（端点+原因）",
      len(topo17["topology_blocked"]) == 1
      and topo17["topology_blocked"][0]["kind"] == "evidence_blocked"
      and len(topo17["topology_blocked"][0]["endpoints"]) == 2
      and "candidate" in topo17["topology_blocked"][0]["reason"])
ce17b = mk_ce("CE17b", "GA2", "GA1", "b", 160.0, "interior", 320.0)
topo17b = sp.build_segment_topology(gas17, gjs17, [ce17b])
check("T17 对照：切线齐全 VJ probable、CE 进遍历并顶点（度数3）",
      topo17b["virtual_junctions"][0]["status"] == "probable"
      and ce17b["topology_status"] == "probable"
      and topo17b["topology_blocked"] == []
      and all(topo17b["vertex_degree"][tv] == 3
              for tv, mem in topo17b["vertex_members"].items()
              if any(m.startswith("VJ") for m in mem)))

# ---------- T18 canonical 消费三类（GPT P1-4 全面复核 P0-2）----------
def mk_ga2(gid, pts, ja, jb, n_obs=1):
    g = mk_ga(gid, pts, ja, jb)
    g["length_px_geom"] = round(sp.polyline_length_px(g["points_drawing"]), 1)
    g["source_observations"] = ["r:X:%s#%d" % (gid, i) for i in range(n_obs)]
    return g


# covered_by：GA2(y40~60) 全含于 GA1(y0~100)
gas18 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4")]
ce18 = mk_ce("CE18", "GA2", "GA1", "b", 160.0, "interior", 320.0)
obs_len18 = {o: 800.0 for o in gas18[0]["source_observations"]}
obs_len18.update({o: 160.0 for o in gas18[1]["source_observations"]})
rels18 = sp.build_arc_overlap_relations(gas18, [ce18], obs_len18)
cmap18 = sp.build_canonical_consumption(gas18, rels18)
check("T18 covered_by 关系与三长度（单路径/并集=800、来源累计=960）",
      rels18[0]["relation"] == "covered_by"
      and rels18[0]["covered_arc"] == "GA2"
      and rels18[0]["canonical_arc"] == "GA1"
      and rels18[0]["lengths_px"]["single_path_length_px"] == 800.0
      and rels18[0]["lengths_px"]["geometric_union_length_px"] == 800.0
      and rels18[0]["lengths_px"]
      ["source_observations_cumulative_length_px"] == 960.0)
em18 = cmap18["covered"]["GA2"]["endpoint_map"]
check("T18 短弧端点不丢（GJ3/GJ4 保留、映射到 canonical 320/480px）",
      em18["a"]["covered_end_global_junction"] == "GJ3"
      and em18["b"]["covered_end_global_junction"] == "GJ4"
      and abs(em18["a"]["canonical_arc_length_pos_px"] - 320.0) < 1.0
      and abs(em18["b"]["canonical_arc_length_pos_px"] - 480.0) < 1.0)
gjs18 = [{"global_junction_id": "GJ%d" % i} for i in range(1, 5)]
topo18 = sp.build_segment_topology(gas18, gjs18, [ce18],
                                   canonical_map=cmap18)
seg18 = [s for s in topo18["arc_segments"] if s["global_arc_id"] == "GA2"]
check("T18 被覆盖子段不进遍历（consumed 标记+canonical 区间+无邻接）",
      len(seg18) == 1 and seg18[0].get("canonical_consumed") is True
      and seg18[0]["canonical_arc"] == "GA1"
      and seg18[0]["canonical_interval_px"] == [320.0, 480.0]
      and topo18["seg_adj"][seg18[0]["segment_id"]] == []
      and ce18["topology_status"] == "canonical_consumed")
# duplicate：同几何两弧，来源观测多者为 canonical（质量规则）
gas18d = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2", n_obs=1),
          mk_ga2("GA2", [(0, 0), (0, 100)], "GJ3", "GJ4", n_obs=2)]
ce18d = mk_ce("CE18d", "GA1", "GA2", "b", 800.0, "b", 800.0)
rels18d = sp.build_arc_overlap_relations(gas18d, [ce18d], {})
check("T18 duplicate canonical 按质量选（观测多者 GA2，非 pair[0]）",
      rels18d[0]["relation"] == "duplicate"
      and rels18d[0]["canonical_arc"] == "GA2"
      and "GA2" in rels18d[0]["canonical_selection_reason"]
      and rels18d[0]["lengths_px"]["geometric_union_length_px"] == 800.0)
# partial_overlap：GA1 y0~100 与 GA3 y80~140 重叠 160px，两弧都
# 遍历，低质量侧（GA3 较短）重叠量扣减，去重总长=并集 1120
gas18p = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
          mk_ga2("GA3", [(0, 80), (0, 140)], "GJ5", "GJ6")]
ce18p = mk_ce("CE18p", "GA1", "GA3", "b", 800.0, "interior", 160.0)
rels18p = sp.build_arc_overlap_relations(gas18p, [ce18p], {})
cmap18p = sp.build_canonical_consumption(gas18p, rels18p)
gjs18p = [{"global_junction_id": "GJ%d" % i} for i in (1, 2, 5, 6)]
topo18p = sp.build_segment_topology(gas18p, gjs18p, [ce18p],
                                    canonical_map=cmap18p)
dedup_total = sum(s["length_px"] - s.get("overlap_duplicate_length_px", 0.0)
                  for s in topo18p["arc_segments"])
check("T18 partial_overlap 去重总长=并集 1120（两弧都遍历）",
      rels18p[0]["relation"] == "partial_overlap"
      and rels18p[0]["lengths_px"]["geometric_union_length_px"] == 1120.0
      and abs(dedup_total - 1120.0) < 0.2
      and cmap18p["partial_duplicate_intervals"].get("GA3") == [[0.0, 160.0]])

# ---------- T19 ambiguous 交点不作遍历顶点（GPT P1-4 全面复核 P0-3）----------
gas19 = [mk_ga("GA1", [(0, 0), (0, 50)], "GJ1", "GJX"),
         mk_ga("GA2", [(0, 50), (0, 100)], "GJX", "GJ2"),
         mk_ga("GA3", [(0, 50), (50, 50)], "GJX", "GJ3")]
gjs19 = [{"global_junction_id": "GJ1", "merge_status": "unmatched"},
         {"global_junction_id": "GJ2", "merge_status": "unmatched"},
         {"global_junction_id": "GJ3", "merge_status": "unmatched"},
         {"global_junction_id": "GJX", "merge_status": "ambiguous"}]
topo19 = sp.build_segment_topology(gas19, gjs19, [])
s19 = {s["global_arc_id"]: s for s in topo19["arc_segments"]}
tvs19 = {s19["GA1"]["end_traversal_vertex"],
         s19["GA2"]["start_traversal_vertex"],
         s19["GA3"]["start_traversal_vertex"]}
check("T19 三块竞争交点：三端各独立顶点、互不连接（终端各1）",
      len(tvs19) == 3
      and all(topo19["vertex_degree"][tv] == 1 for tv in tvs19)
      and all(topo19["seg_adj"][s["segment_id"]] == []
              for s in topo19["arc_segments"]))
gjs19b = [dict(g, merge_status="probable_match") if g["global_junction_id"]
          == "GJX" else g for g in gjs19]
topo19b = sp.build_segment_topology(gas19, gjs19b, [])
s19b = {s["global_arc_id"]: s for s in topo19b["arc_segments"]}
check("T19 对照：probable_match 交点三端同顶点（度数3）",
      s19b["GA1"]["end_traversal_vertex"]
      == s19b["GA2"]["start_traversal_vertex"]
      == s19b["GA3"]["start_traversal_vertex"]
      and topo19b["vertex_degree"]
      [s19b["GA1"]["end_traversal_vertex"]] == 3)

# ---------- T20 证据排序缺失切线在后（GPT P1-4 全面复核 P1-1）----------
es = [mk_ce15("CEmiss", "GA1", "b", 800.0, "GA3", "a", 0.0, dist=0.1,
              tang=None),
      mk_ce15("CEfull", "GA1", "b", 800.0, "GA2", "a", 0.0, dist=0.1,
              tang=5.0)]
cg = sp.adjudicate_continuation_conflicts(es)
rank20 = cg[0]["evidence_ranking"]
check("T20 同距离完整 5° 排在切线缺失之前",
      rank20[0]["continuation_id"] == "CEfull"
      and rank20[1]["continuation_id"] == "CEmiss")
check("T20 排序输出证据完整度与缺失字段",
      rank20[0]["evidence_completeness"] == "complete"
      and rank20[0]["missing_fields"] == []
      and rank20[1]["evidence_completeness"] == "missing"
      and rank20[1]["missing_fields"]
      == ["bx_tangent_diff_deg", "arc_tangent_diff_deg"]
      and "缺失" in cg[0]["ranking_basis"])

# ---------- T21 同弧对多 CE 回指不丢（GPT P1-4 全面复核 P1-3）----------
gas21 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA3", [(0, 80), (0, 140)], "GJ5", "GJ6")]
ce21a = mk_ce("CE21a", "GA1", "GA3", "b", 800.0, "interior", 160.0)
ce21b = mk_ce("CE21b", "GA1", "GA3", "interior", 640.0, "a", 0.0)
rels21 = sp.build_arc_overlap_relations(gas21, [ce21a, ce21b], {})
check("T21 同 GA 对两 CE：一条几何关系、回指两条不丢",
      len(rels21) == 1
      and rels21[0]["continuation_ids"] == ["CE21a", "CE21b"]
      and len(rels21[0]["continuation_attachments"]) == 2
      and rels21[0]["continuation_attachments"][1]
      ["attachment_a_global"]["arc_length_pos_px"] == 640.0)

# ---------- T22 同弧多 partial 关系区间并集（审查 Y-1）----------
# GA3(y80~140) 同时是 GA1(y0~100) 与 GA5(y110~190) 两条 partial
# 关系的低质量侧：重复区间 [0,160]+[240,480] 须累积取并集，
# 去重总长=并集 1520（旧赋值覆盖会只剩一条、去重长多报）
gas22 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA3", [(0, 80), (0, 140)], "GJ5", "GJ6"),
         mk_ga2("GA5", [(0, 110), (0, 190)], "GJ7", "GJ8")]
ce22a = mk_ce("CE22a", "GA1", "GA3", "b", 800.0, "interior", 160.0)
ce22b = mk_ce("CE22b", "GA5", "GA3", "a", 0.0, "interior", 240.0)
rels22 = sp.build_arc_overlap_relations(gas22, [ce22a, ce22b], {})
cmap22 = sp.build_canonical_consumption(gas22, rels22)
gjs22 = [{"global_junction_id": "GJ%d" % i} for i in (1, 2, 5, 6, 7, 8)]
topo22 = sp.build_segment_topology(gas22, gjs22, [ce22a, ce22b],
                                   canonical_map=cmap22)
dedup22 = sum(s["length_px"] - s.get("overlap_duplicate_length_px", 0.0)
              for s in topo22["arc_segments"])
check("T22 同弧两条 partial：重复区间累积取并集、去重长=并集 1520",
      len(rels22) == 2
      and cmap22["partial_duplicate_intervals"].get("GA3")
      == [[0.0, 160.0], [240.0, 480.0]]
      and abs(dedup22 - 1520.0) < 0.2)
# 同一被覆盖弧两条 covered_by：不静默覆盖，保留首条+冲突记录
gas22c = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
          mk_ga2("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4"),
          mk_ga2("GA5", [(0, 30), (0, 90)], "GJ7", "GJ8")]
ce22c1 = mk_ce("CE22c1", "GA2", "GA1", "b", 160.0, "interior", 320.0)
ce22c2 = mk_ce("CE22c2", "GA2", "GA5", "b", 160.0, "interior", 240.0)
rels22c = sp.build_arc_overlap_relations(gas22c, [ce22c1, ce22c2], {})
cmap22c = sp.build_canonical_consumption(gas22c, rels22c)
check("T22 同弧两条 covered_by：保留首条映射+冲突记录不静默覆盖",
      len(cmap22c["covered_conflicts"]) == 1
      and cmap22c["covered"]["GA2"]["canonical_arc"] in ("GA1", "GA5")
      and cmap22c["covered"]["GA2"].get("also_covered_relation_ids")
      and cmap22c["covered_conflicts"][0]["covered_arc"] == "GA2")

# ---------- T23 冲突组审计字段（GPT P1-4 全面复核 P1-2）----------
def mk_ce23(cid, ga, end_a, pos_a, gb, end_b, pos_b, status="probable",
            dist=0.1, tang=0.0, tile_a="TA", tile_b="TB", supporting=()):
    return {"continuation_id": cid, "status": status,
            "status_reason": "r", "kind": "coincident_bx",
            "bx_a": "run:%s:%s-BX-1" % (tile_a, cid),
            "bx_b": "run:%s:%s-BX-2" % (tile_b, cid),
            "tile_a": tile_a, "tile_b": tile_b,
            "arc_a": "run:%s:ARC-%s-a" % (tile_a, cid),
            "arc_b": "run:%s:ARC-%s-b" % (tile_b, cid),
            "dist_units": dist,
            "bx_tangent_diff_deg": tang, "arc_tangent_diff_deg": tang,
            "global_arc_a": ga, "global_arc_b": gb,
            "attachment_a": {"end": end_a}, "attachment_b": {"end": end_b},
            "attachment_a_global": {
                "valid": True, "end": end_a, "arc_length_pos_px": pos_a,
                "point_drawing": [100.0, 200.0]},
            "attachment_b_global": {
                "valid": True, "end": end_b, "arc_length_pos_px": pos_b,
                "point_drawing": [100.0, 210.0]},
            "supporting": list(supporting)}


# ① 审计字段齐：BX 身份/tile 对/局部弧观测/附着坐标/竞争侧来源
sup23 = [{"bx_a": "run:TC:CEa-BX-9", "bx_b": "run:TD:CEa-BX-8",
          "kind": "through_arc", "tile_a": "TC", "tile_b": "TD",
          "arc_a": "run:TC:ARC-9", "arc_b": "run:TD:ARC-8",
          "dist_units": 0.3,
          "attachment_a_global": {"valid": True, "end": "b",
                                  "arc_length_pos_px": 800.0},
          "attachment_b_global": {"valid": True, "end": "a",
                                  "arc_length_pos_px": 0.0}}]
es = [mk_ce23("CEa", "GA1", "b", 800.0, "GA2", "a", 0.0,
              supporting=sup23),
      mk_ce23("CEb", "GA1", "b", 800.0, "GA3", "a", 0.0, dist=0.2,
              tile_a="TE", tile_b="TF")]
cg = sp.adjudicate_continuation_conflicts(es)
aud = {a["continuation_id"]: a for a in cg[0]["audit"]}
check("T23 审计字段齐（BX/tile对/局部弧观测/附着坐标/竞争侧来源）",
      len(cg) == 1
      and aud["CEa"]["bx_a"] == "run:TA:CEa-BX-1"
      and aud["CEa"]["bx_b"] == "run:TB:CEa-BX-2"
      and aud["CEa"]["tile_pair"] == ["TA", "TB"]
      and aud["CEa"]["local_arc_observation_ids"]
      == ["run:TA:ARC-CEa-a", "run:TB:ARC-CEa-b"]
      and aud["CEa"]["claim_sides"] == ["a"]
      and aud["CEa"]["claim_local_sources"][0]
      ["local_arc_observation_id"] == "run:TA:ARC-CEa-a"
      and aud["CEa"]["claim_local_sources"][0]["tile"] == "TA"
      and aud["CEa"]["attachment_a_global"]["point_drawing"]
      == [100.0, 200.0]
      and aud["CEa"]["attachment_b_global"]["arc_length_pos_px"] == 0.0)
check("T23 supporting 来源与组级 bx_ids/tile_pairs 汇总",
      aud["CEa"]["supporting_sources"][0]["bx_a"] == "run:TC:CEa-BX-9"
      and aud["CEa"]["supporting_sources"][0]["tile_pair"] == ["TC", "TD"]
      and aud["CEa"]["supporting_sources"][0]
      ["local_arc_observation_ids"] == ["run:TC:ARC-9", "run:TD:ARC-8"]
      and set(cg[0]["bx_ids"]) == {
          "run:TA:CEa-BX-1", "run:TB:CEa-BX-2", "run:TC:CEa-BX-9",
          "run:TD:CEa-BX-8", "run:TE:CEb-BX-1", "run:TF:CEb-BX-2"}
      and cg[0]["tile_pairs"] == [["TA", "TB"], ["TC", "TD"],
                                  ["TE", "TF"]])
# ② 三边链式共享 CE：CE2 两端分别入两组（链 CE1-CE2-CE3），
#    审计 claim_sides 逐组正确、三边全降
es = [mk_ce23("CE1", "GA1", "b", 800.0, "GA2", "a", 0.0),
      mk_ce23("CE2", "GA1", "b", 800.0, "GA5", "a", 0.0, dist=0.2),
      mk_ce23("CE3", "GA5", "a", 0.0, "GA3", "a", 0.0, dist=0.3)]
cg = sp.adjudicate_continuation_conflicts(es)
aud1 = {a["continuation_id"]: a for a in cg[0]["audit"]}
aud2 = {a["continuation_id"]: a for a in cg[1]["audit"]}
check("T23 三边链式共享 CE2：两组、claim_sides 逐组对、全降",
      len(cg) == 2 and aud1["CE2"]["claim_sides"] == ["a"]
      and aud2["CE2"]["claim_sides"] == ["b"]
      and es[1]["conflict_group_ids"] == ["CG001", "CG002"]
      and all(e["status"] == "candidate" for e in es))
# ③ 端点与内部相邻边界：端点 b 与内部 780px（距端 20>tol）不
#    交叉判；内部 780 与 790（差 10<=tol）互斥，端点边不入组
es = [mk_ce23("CEend", "GA1", "b", 800.0, "GA2", "a", 0.0),
      mk_ce23("CEi1", "GA3", "b", 160.0, "GA1", "interior", 780.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T23 端点与内部相邻（780px）不交叉判、无冲突",
      cg == [] and all(e["status"] == "probable" for e in es))
es = [mk_ce23("CEend", "GA1", "b", 800.0, "GA2", "a", 0.0),
      mk_ce23("CEi1", "GA3", "b", 160.0, "GA1", "interior", 780.0),
      mk_ce23("CEi2", "GA4", "b", 160.0, "GA1", "interior", 790.0)]
cg = sp.adjudicate_continuation_conflicts(es)
check("T23 内部相邻 780/790 互斥成组、端点边不入组保持 probable",
      len(cg) == 1 and set(cg[0]["continuation_ids"]) == {"CEi1", "CEi2"}
      and es[0]["status"] == "probable")
# ④ 输入顺序/tile 组合顺序变更：组 id/成员/原因/审计不变
import copy as _copy
base23 = [mk_ce23("CE1", "GA1", "b", 800.0, "GA5", "a", 0.0),
          mk_ce23("CE2", "GA1", "b", 800.0, "GA2", "a", 0.0, dist=0.2),
          mk_ce23("CE3", "GA5", "a", 0.0, "GA3", "a", 0.0, dist=0.3),
          mk_ce23("CE4", "GA7", "b", 160.0, "GA9", "interior", 100.0),
          mk_ce23("CE5", "GA8", "b", 160.0, "GA9", "interior", 105.0,
                  dist=0.4)]
cg_a = sp.adjudicate_continuation_conflicts(_copy.deepcopy(base23))
cg_b = sp.adjudicate_continuation_conflicts(
    _copy.deepcopy(list(reversed(base23))))
check("T23 输入逆序：冲突组 id/成员/原因/审计完全一致",
      cg_a == cg_b and len(cg_a) == 3)
# ⑤ 真实数据：冲突组带审计、tile 对非空、bx_ids 非空
check("T23 真实数据冲突组审计齐（tile 对/BX 身份/附着坐标）",
      all(g.get("audit") and g["bx_ids"]
          and all(a["tile_pair"][0] and a["tile_pair"][1]
                  and a["attachment_a_global"]["point_drawing"]
                  for a in g["audit"])
          for g in res["continuation_conflict_groups"]))

# ---------- T24 overlap 回折/跳变保护（GPT P1-4 全面复核 P1-4）----------
# ① U 形回折：源线沿目标竖线去程后斜折回（回程 x 0→0.2 在
#    容差内、方向近竖直不过切向门），投影弧长 0→400→0 回折；
#    真值覆盖区间 [0,400]px 只计一次（旧 abs 累计会算 ~800）
ov = sp.polyline_overlap([(0, 0), (0, 50), (0.2, 0)],
                         [(0, 0), (0, 50)])
check("T24 U形回折：覆盖长≈400（不重复累计）+回折拆分标记",
      abs(ov["overlap_length_px_on_b"] - 400) <= 8
      and ov["ambiguous_on_b"]
      and ov["ambiguity_on_b"]["foldback_splits"] >= 1)
# ② 自接近双线跳变：目标为间距 0.6 的双臂回路，源线浅角斜穿
#    两臂，投影中途跳臂；真值两区间 [0,200]+[~605,~805] 长 400
ov = sp.polyline_overlap([(0, 0.1), (20, 0.1), (30, 0.5), (50, 0.5)],
                         [(0, 0), (50, 0), (50, 0.6), (0, 0.6)])
check("T24 自接近跳臂：拆两区间、长≈400、跳变标记",
      len(ov["intervals_on_b_px"]) == 2
      and abs(ov["overlap_length_px_on_b"] - 400) <= 16
      and ov["ambiguity_on_b"]["jump_splits"] >= 1
      and ov["ambiguous_on_b"])
# ③ 同一目标段多次投影：源线 0→50→20→80 往返，真值并集
#    [0,640]px（旧 abs 累计 1120）
ov = sp.polyline_overlap([(0, 0.2), (50, 0.2), (20, 0.2), (80, 0.2)],
                         [(0, 0), (100, 0)])
check("T24 同段多次投影：并集长≈640、三段区间、回折拆分>=2",
      abs(ov["overlap_length_px_on_b"] - 640) <= 16
      and len(ov["intervals_on_b_px"]) == 3
      and ov["ambiguity_on_b"]["foldback_splits"] >= 2)
# ④ 采样跨折点不误拆：源=目标同形 L 形，全长覆盖无歧义
ov = sp.polyline_overlap([(0, 0), (50, 0), (50, 50)],
                         [(0, 0), (50, 0), (50, 50)])
check("T24 跨折点：全长 800、无拆分、无歧义",
      abs(ov["overlap_length_px_on_b"] - 800) <= 8
      and not ov["ambiguous_on_b"]
      and len(ov["intervals_on_b_px"]) == 1)
# ⑤ 垂直交叉不算覆盖：源线垂直穿过目标，切向拒绝
ov = sp.polyline_overlap([(50, -10), (50, 10)], [(0, 0), (100, 0)])
check("T24 垂直交叉：覆盖长 0、切向拒绝计数>0",
      ov["overlap_length_px_on_b"] == 0
      and ov["ambiguity_on_b"]["tangent_rejects"] >= 1
      and ov["ambiguous_on_b"])
# ⑥ 对角阶梯（45° 步进）不误拒：骨架阶梯抖动是正常同物重叠
stair = [(0.25 * (i % 2), 0.25 * i) for i in range(201)]
ov = sp.polyline_overlap(stair, [(0, 0), (0, 50)])
check("T24 45°阶梯：全长覆盖、切向拒绝 0、无歧义",
      abs(ov["overlap_length_px_on_b"] - 400) <= 16
      and ov["ambiguity_on_b"]["tangent_rejects"] == 0
      and not ov["ambiguous_on_b"])

# ---------- T25 端到端几何断言（GPT P1-4 全面复核 P1-5，真实 JSON）----------
segs25 = {s["segment_id"]: s for s in res["arc_segments"]}
gas25 = {g["global_arc_id"]: g for g in res["global_arcs"]}
ces25 = {c["continuation_id"]: c for c in res["continuation_edges"]}


def _seg_end_pt(s, tv):
    return s["points_drawing"][0] \
        if s["start_traversal_vertex"] == tv else s["points_drawing"][-1]


# ① 序列几何连续：相邻子段共享遍历顶点且该顶点处几何端点重合
cont_ok = True
for sq in res["path_sequences"]:
    for s1id, s2id in zip(sq["segment_ids"], sq["segment_ids"][1:]):
        s1, s2 = segs25[s1id], segs25[s2id]
        shared = {s1["start_traversal_vertex"],
                  s1["end_traversal_vertex"]} & \
            {s2["start_traversal_vertex"], s2["end_traversal_vertex"]}
        if not shared:
            cont_ok = False
            break
        tv = next(iter(shared))
        p1, p2 = _seg_end_pt(s1, tv), _seg_end_pt(s2, tv)
        # 端点重合容差=交点归并容差（complete-link 组内两两<=此值）；
        # 扩块实测最大 0.515 单位（4 块时 0.5 标定在扩块后差 0.015）
        if math.hypot(p1[0] - p2[0], p1[1] - p2[1]) \
                > config.STITCH_JUNCTION_TOL_UNITS:
            cont_ok = False
            break
check("T25 序列几何连续（相邻子段共享顶点、端点重合<=交点归并容差）",
      cont_ok)
# ② 序列长度=子段和（原长与去重长双口径）
check("T25 序列长度=子段长度和（双口径逐条核对）",
      all(abs(sq["length_px"] - sum(segs25[s]["length_px"]
                                    for s in sq["segment_ids"])) <= 0.2
          and abs(sq["length_px_deduped"] - sum(
              segs25[s]["length_px"]
              - segs25[s].get("overlap_duplicate_length_px", 0.0)
              for s in sq["segment_ids"])) <= 0.2
          for sq in res["path_sequences"]))
# ③ 同 GA 子段区间：连续、无重叠、覆盖 [0, 几何全长]
iv_ok = True
for gid, ga in gas25.items():
    ivs = sorted(s["interval_px"] for s in res["arc_segments"]
                 if s["global_arc_id"] == gid)
    if not ivs or abs(ivs[0][0]) > 0.15 \
            or abs(ivs[-1][1] - ga["length_px_geom"]) > 0.2 \
            or any(abs(ivs[i + 1][0] - ivs[i][1]) > 0.15
                   for i in range(len(ivs) - 1)):
        iv_ok = False
        break
check("T25 同弧子段区间连续无重叠、覆盖全长", iv_ok)
# ④ ambiguous GJ 隔离：落在该交点的子段端遍历顶点两两不同
amb_gj = {g["global_junction_id"] for g in res["global_junctions"]
          if g["merge_status"] in ("ambiguous", "conflict")}
iso_ok = True
for gjid in amb_gj:
    tvs = []
    for s in res["arc_segments"]:
        if s["start_vertex"] == gjid:
            tvs.append(s["start_traversal_vertex"])
        if s["end_vertex"] == gjid:
            tvs.append(s["end_traversal_vertex"])
    if len(tvs) != len(set(tvs)):
        iso_ok = False
        break
check("T25 ambiguous 交点隔离（同交点子段端遍历顶点两两不同）",
      iso_ok and len(amb_gj) > 0)
# ⑤ candidate VJ/CE 不连接：序列连接只引用 topology probable 的 CE；
#    topology 非 probable 的 CE 不出现在任何序列连接中
conn_cids = set()
for sq in res["path_sequences"]:
    for c in sq["connections"]:
        conn_cids.update(c.get("continuation_ids", []))
check("T25 序列连接只消费 topology probable 的 CE",
      all(ces25[c]["topology_status"] == "probable" for c in conn_cids)
      and all(c["continuation_id"] not in conn_cids
              for c in res["continuation_edges"]
              if c.get("topology_status") != "probable"))
# ⑥ canonical 真实影响长度：被覆盖弧子段全 consumed 且不入序列；
#    序列去重总长 = 全弧几何总长 - 被覆盖子段长 - partial 重复量
in_seq = {s for sq in res["path_sequences"] for s in sq["segment_ids"]}
consumed = [s for s in res["arc_segments"] if s.get("canonical_consumed")]
# 守恒式：去重总长 = 全弧几何总长 - 被覆盖子段全长
# - 未消费子段的 partial 重复量（被覆盖子段的重复量已含在其全长
# 扣除内，再减一次会双扣——扩块实测双扣 1717.8px，4 块时被覆盖
# 子段重复量恰为 0 未暴露）
check("T25 canonical 消费真实生效（被覆盖子段不入序列、总长守恒）",
      consumed and all(s["segment_id"] not in in_seq for s in consumed)
      and abs(sum(sq["length_px_deduped"]
                  for sq in res["path_sequences"])
              - (sum(g["length_px_geom"] for g in res["global_arcs"])
                 - sum(s["length_px"] for s in consumed)
                 - sum(s.get("overlap_duplicate_length_px", 0.0)
                       for s in res["arc_segments"]
                       if not s.get("canonical_consumed")))) <= 1.0)
# ⑦ 多 CE 回指完整：每条 CE 恰属一条 overlap relation
rel_cids = [c for r in res["arc_overlap_relations"]
            for c in r["continuation_ids"]]
check("T25 每条 CE 恰回指一条 overlap relation（不丢不重）",
      sorted(rel_cids) == sorted(ces25))
# ⑧ JSON 与回绘图几何一致：按 tiles bbox 重建变换，子段采样点
#    与 VJ 点须落在图上非白像素（不只比哈希）
import cv2 as _cv2
img = _cv2.imread(str(_PROJECT_ROOT / config.STITCH_REDRAW_14TILES_BASELINE_REL))
bbs = [t["bbox_drawing"] for t in res["tiles"]]
_x1 = min(b[0] for b in bbs)
_x2 = max(b[2] for b in bbs)
_y1 = min(b[1] for b in bbs)
_y2 = max(b[3] for b in bbs)
H25, W25 = img.shape[:2]


def _hit(p, r):
    cx = int((p[0] - _x1) * sp.PPU)
    cy = int((_y2 - p[1]) * sp.PPU)
    patch = img[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1]
    return bool((patch < 250).any())


seg_hit = all(
    _hit(s["points_drawing"][len(s["points_drawing"]) // 2], 2)
    for s in res["arc_segments"] if len(s["points_drawing"]) >= 2)
vj_hit = all(_hit(v["point_drawing"], 4)
             for v in res["virtual_junctions"])
check("T25 回绘图尺寸与 JSON 坐标系一致、子段/VJ 几何落图",
      W25 == int((_x2 - _x1) * sp.PPU)
      and H25 == int((_y2 - _y1) * sp.PPU) and seg_hit and vj_hit)

# ---------- T26 P0-A 按覆盖区间消费、独有尾段保留（GPT 32de1444 复核）----------
def _seqs_of(topo, gas_, gjs_, ces_):
    return sp.build_path_sequences(
        topo["arc_segments"], topo["seg_adj"], topo["vertex_members"],
        {g["global_junction_id"]: g for g in gjs_},
        {v["virtual_junction_id"]: v for v in topo["virtual_junctions"]},
        ces_,
        cj_by_id={c["canonical_junction_id"]: c
                  for c in topo["canonical_junctions"]})


def _dedup_total(seqs_):
    return round(sum(q["length_px_deduped"] for q in seqs_), 1)


# ① 96% 覆盖（duplicate，canonical=GA1）但 b 端留 32px 独有
# 尾段：GA1 y0~100（800px），GA2 y4~104（800px），重叠 768px；
# 覆盖区间边界在被覆盖弧 768px、投影到 canonical 端点 800px
gas26 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA2", [(0, 4), (0, 104)], "GJ3", "GJ4")]
gjs26 = [{"global_junction_id": "GJ%d" % i,
          "merge_status": "probable_match"} for i in range(1, 5)]
ce26 = mk_ce("CE26", "GA2", "GA1", "b", 800.0, "interior", 320.0)
rels26 = sp.build_arc_overlap_relations(gas26, [ce26], {})
cmap26 = sp.build_canonical_consumption(gas26, rels26, gjs26)
topo26 = sp.build_segment_topology(gas26, gjs26, [ce26],
                                   canonical_map=cmap26)
segs26_ga2 = sorted([s for s in topo26["arc_segments"]
                     if s["global_arc_id"] == "GA2"],
                    key=lambda s: s["interval_px"][0])
tail26 = [s for s in segs26_ga2 if s.get("covered_arc_tail")]
seqs26 = _seqs_of(topo26, gas26, gjs26, [ce26])
in_seq26 = {s for q in seqs26 for s in q["segment_ids"]}
check("T26 96%覆盖判 duplicate、消费映射含区间边界迁移",
      rels26[0]["relation"] == "duplicate"
      and rels26[0]["canonical_arc"] == "GA1"
      and cmap26["covered"]["GA2"]["covered_intervals_on_covered_px"]
      == [[0.0, 768.0]]
      and len(cmap26["covered"]["GA2"]["boundary_migrations"]) == 1
      and cmap26["covered"]["GA2"]["boundary_migrations"][0][
          "canonical_pos_px"] == 800.0)
check("T26 独有尾段不被消费（区间内 consumed、尾段 walkable）",
      len(segs26_ga2) == 2
      and segs26_ga2[0].get("canonical_consumed") is True
      and segs26_ga2[0]["interval_px"] == [0.0, 768.0]
      and len(tail26) == 1
      and tail26[0]["interval_px"] == [768.0, 800.0]
      and not tail26[0].get("canonical_consumed"))
check("T26 尾段进 path_sequences、端点存在、并集长=832",
      tail26[0]["segment_id"] in in_seq26
      and tail26[0]["end_vertex"] == "GJ4"
      and tail26[0]["start_vertex"].startswith("CJ")
      and abs(_dedup_total(seqs26) - 832.0) <= 0.2
      and abs(rels26[0]["lengths_px"]["geometric_union_length_px"]
              - 832.0) <= 0.2)
# ①b covered_by + 内部边界：GA2 沿 GA1 走到 y100 后斜出
# （斜出段 35.8px，覆盖率 768/803.8=0.955），覆盖区间边界
# 投影到 GA1 内部 800px（GA1 全长 960px），CJ 两侧切段
gas26d = [mk_ga2("GA1", [(0, 0), (0, 120)], "GJ1", "GJ2"),
          mk_ga2("GA2", [(0, 4), (0, 100), (4, 102)], "GJ3", "GJ4")]
ce26d = mk_ce("CE26d", "GA2", "GA1", "b", 803.8, "interior", 320.0)
rels26d = sp.build_arc_overlap_relations(gas26d, [ce26d], {})
cmap26d = sp.build_canonical_consumption(gas26d, rels26d, gjs26)
topo26d = sp.build_segment_topology(gas26d, gjs26, [ce26d],
                                    canonical_map=cmap26d)
segs26d = sorted([s for s in topo26d["arc_segments"]
                  if s["global_arc_id"] == "GA2"],
                 key=lambda s: s["interval_px"][0])
tail26d = [s for s in segs26d if s.get("covered_arc_tail")]
seqs26d = _seqs_of(topo26d, gas26d, gjs26, [ce26d])
in_seq26d = {s for q in seqs26d for s in q["segment_ids"]}
cj26d = topo26d["canonical_junctions"]
check("T26 covered_by 斜出尾段（内部边界 CJ 两侧切段、并集长）",
      rels26d[0]["relation"] == "covered_by"
      and rels26d[0]["covered_arc"] == "GA2"
      and len(cj26d) == 1 and cj26d[0]["kind"] == "interval_boundary"
      and abs(cj26d[0]["canonical_pos_px"] - 800.0) <= 8.0
      and len(tail26d) == 1
      and tail26d[0]["segment_id"] in in_seq26d
      and topo26d["vertex_degree"][cj26d[0]["canonical_junction_id"]]
      == 3
      and abs(_dedup_total(seqs26d)
              - rels26d[0]["lengths_px"][
                  "geometric_union_length_px"]) <= 8.0)
# ② 90% 覆盖（<0.95 不判 covered_by）：partial_overlap 两弧都
# 遍历，去重总长=并集 880（GA1 800 + GA2 独有 80）
gas26b = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
          mk_ga2("GA2", [(0, 10), (0, 110)], "GJ3", "GJ4")]
ce26b = mk_ce("CE26b", "GA2", "GA1", "b", 800.0, "b", 800.0)
rels26b = sp.build_arc_overlap_relations(gas26b, [ce26b], {})
cmap26b = sp.build_canonical_consumption(gas26b, rels26b, gjs26)
topo26b = sp.build_segment_topology(gas26b, gjs26, [ce26b],
                                    canonical_map=cmap26b)
seqs26b = _seqs_of(topo26b, gas26b, gjs26, [ce26b])
check("T26 90%覆盖判 partial_overlap、无整弧消费、去重长=并集880",
      rels26b[0]["relation"] == "partial_overlap"
      and cmap26b["covered"] == {}
      and not any(s.get("canonical_consumed")
                  for s in topo26b["arc_segments"])
      and abs(_dedup_total(seqs26b) - 880.0) <= 0.2)
# ③ 双侧尾段：GA1 为 L 形（y0~100 后折向 x20，全长 960px），
# GA2 直线 y-2~102（832px）两端各超出 GA1 竖段 16px，重叠
# 800（GA2 覆盖率 96.2% covered_by，GA1 覆盖率 83.3%）
gas26c = [mk_ga2("GA1", [(0, 0), (0, 100), (20, 100)], "GJ1", "GJ2"),
          mk_ga2("GA2", [(0, -2), (0, 102)], "GJ3", "GJ4")]
ce26c = mk_ce("CE26c", "GA2", "GA1", "b", 832.0, "interior", 800.0)
rels26c = sp.build_arc_overlap_relations(gas26c, [ce26c], {})
cmap26c = sp.build_canonical_consumption(gas26c, rels26c, gjs26)
topo26c = sp.build_segment_topology(gas26c, gjs26, [ce26c],
                                    canonical_map=cmap26c)
segs26c = sorted([s for s in topo26c["arc_segments"]
                  if s["global_arc_id"] == "GA2"],
                 key=lambda s: s["interval_px"][0])
seqs26c = _seqs_of(topo26c, gas26c, gjs26, [ce26c])
in_seq26c = {s for q in seqs26c for s in q["segment_ids"]}
check("T26 双侧尾段各保留（两尾段入序列、并集长=992）",
      rels26c[0]["relation"] == "covered_by"
      and [s["interval_px"] for s in segs26c]
      == [[0.0, 16.0], [16.0, 816.0], [816.0, 832.0]]
      and segs26c[1].get("canonical_consumed") is True
      and all(s.get("covered_arc_tail") for s in
              (segs26c[0], segs26c[2]))
      and all(s["segment_id"] in in_seq26c
              for s in (segs26c[0], segs26c[2]))
      and abs(_dedup_total(seqs26c) - 992.0) <= 0.2)
# ④ CE 附着在尾段时不被消费门阻断：CE26 附着 GA2 b 端 800px
# （尾段内）→ topology_status 应为 probable 而非 canonical_consumed
check("T26 CE 附着尾段不被消费门阻断（topology probable）",
      ce26["topology_status"] == "probable")

# ---------- T27 P0-B 端点入射迁移（GPT 32de1444 复核）----------
# GA2 全含于 GA1；GA3 自 GA2 的 a 端交点 GJ3 横出（第三条弧）
gas27 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA2", [(0, 40), (0, 60)], "GJ3", "GJ4"),
         mk_ga2("GA3", [(0, 40), (50, 40)], "GJ3", "GJ5")]
gjs27 = [{"global_junction_id": "GJ%d" % i,
          "merge_status": "probable_match"} for i in range(1, 6)]
ce27 = mk_ce("CE27", "GA2", "GA1", "b", 160.0, "interior", 480.0)
rels27 = sp.build_arc_overlap_relations(gas27, [ce27], {})
cmap27 = sp.build_canonical_consumption(gas27, rels27, gjs27)
topo27 = sp.build_segment_topology(gas27, gjs27, [ce27],
                                   canonical_map=cmap27)
seg27_ga3 = [s for s in topo27["arc_segments"]
             if s["global_arc_id"] == "GA3"][0]
cj27 = topo27["canonical_junctions"]
seqs27 = _seqs_of(topo27, gas27, gjs27, [ce27])
check("T27 端点迁移清单（GJ3→canonical 320px 内部、第三弧 GA3）",
      len(cmap27["covered"]["GA2"]["endpoint_migrations"]) == 1
      and cmap27["covered"]["GA2"]["endpoint_migrations"][0][
          "covered_end_global_junction"] == "GJ3"
      and cmap27["covered"]["GA2"]["endpoint_migrations"][0][
          "other_incident_arcs"] == ["GA3"]
      and cmap27["covered"]["GA2"]["endpoint_migrations"][0][
          "canonical_pos_px"] == 320.0
      and cmap27["covered"]["GA2"]["endpoint_migrations"][0][
          "kind"] == "endpoint_interior")
check("T27 第三弧迁入 canonical 顶点（CJ 度数3、GA3 端在 CJ）",
      len(cj27) == 1 and cj27[0]["kind"] == "endpoint_migration"
      and topo27["vertex_degree"][cj27[0]["canonical_junction_id"]]
      == 3
      and seg27_ga3["start_traversal_vertex"]
      == cj27[0]["canonical_junction_id"]
      and "GJ3" in topo27["vertex_members"][
          cj27[0]["canonical_junction_id"]])
check("T27 序列连通与长度（GA1 全长800 + GA3 400 自 CJ 出发）",
      any(q["global_arc_ids"] == ["GA1"]
          and abs(q["length_px_deduped"] - 800.0) <= 0.2
          for q in seqs27)
      and any(q["global_arc_ids"] == ["GA3"]
              and q["from_vertex"]["vertex"]
              == cj27[0]["canonical_junction_id"]
              and abs(q["length_px_deduped"] - 400.0) <= 0.2
              for q in seqs27)
      and abs(_dedup_total(seqs27) - 1200.0) <= 0.2)
# 对照：被覆盖端交点 ambiguous → 不可安全迁移，整条关系降级
# blocked，两弧保留不消费
gjs27b = [dict(g) for g in gjs27]
gjs27b[2]["merge_status"] = "ambiguous"  # GJ3
ce27b = mk_ce("CE27b", "GA2", "GA1", "b", 160.0, "interior", 480.0)
rels27b = sp.build_arc_overlap_relations(gas27, [ce27b], {})
cmap27b = sp.build_canonical_consumption(gas27, rels27b, gjs27b)
topo27b = sp.build_segment_topology(gas27, gjs27b, [ce27b],
                                    canonical_map=cmap27b)
check("T27 交点 ambiguous 不可迁移→关系降级 blocked 不消费",
      cmap27b["covered"] == {}
      and len(cmap27b["blocked_relations"]) == 1
      and cmap27b["blocked_relations"][0]["status"]
      == "blocked_unsafe_migration"
      and rels27b[0]["canonical_consumption"]["status"]
      == "blocked_unsafe_migration"
      and not any(s.get("canonical_consumed")
                  for s in topo27b["arc_segments"]))

# ---------- T28 overlap 歧义门（GPT 32de1444 复核新增风险）----------
# 端到端探针：GA2 末端折返 32px（投影回折触发 ambiguity），
# 覆盖比例 0.962 仍超 duplicate 阈值 → 不得生成 canonical_consumed
gas28 = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
         mk_ga2("GA2", [(0, 0), (0, 100), (0, 96)], "GJ3", "GJ4")]
ce28 = mk_ce("CE28", "GA2", "GA1", "b", 832.0, "b", 800.0)
rels28 = sp.build_arc_overlap_relations(gas28, [ce28], {})
cmap28 = sp.build_canonical_consumption(gas28, rels28, gjs26)
topo28 = sp.build_segment_topology(gas28, gjs26, [ce28],
                                   canonical_map=cmap28)
check("T28 折返触发 ambiguity 且覆盖超阈值→不消费（端到端）",
      rels28[0]["overlap_ambiguous"] is True
      and rels28[0]["cover_frac_on_b"] >= config.STITCH_COVER_FRAC_MIN
      and cmap28["covered"] == {}
      and cmap28["blocked_relations"][0]["status"]
      == "blocked_ambiguous"
      and rels28[0]["canonical_consumption"]["status"]
      == "blocked_ambiguous"
      and not any(s.get("canonical_consumed")
                  for s in topo28["arc_segments"]))
# 对照：同几何无折返（GA2 y0~100 直线 duplicate）正常消费
gas28b = [mk_ga2("GA1", [(0, 0), (0, 100)], "GJ1", "GJ2"),
          mk_ga2("GA2", [(0, 0), (0, 100)], "GJ3", "GJ4", n_obs=2)]
ce28b = mk_ce("CE28b", "GA2", "GA1", "b", 800.0, "b", 800.0)
rels28b = sp.build_arc_overlap_relations(gas28b, [ce28b], {})
cmap28b = sp.build_canonical_consumption(gas28b, rels28b, gjs26)
check("T28 对照无歧义 duplicate 正常消费（歧义门不误伤）",
      rels28b[0]["overlap_ambiguous"] is False
      and "GA1" in cmap28b["covered"]
      and cmap28b["blocked_relations"] == []
      and rels28b[0]["canonical_consumption"]["status"] == "consumed")

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
sys.exit(1 if fails else 0)
