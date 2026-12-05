# -*- coding: utf-8 -*-
"""stitch_pilot BX 接续与节点整改测试（GPT R55 第二轮复核 R1+R3）。

覆盖：
- T1 折线最近投影：段内投影/端点外投影/弧长位置/切线；
- T2 节点 compatible 三类反例：位置近尺寸异拒、尺寸似位置超限拒、
  全过才 compatible（逐项阈值输出）；
- T3 BX 关联弧端点：端点处 BX 关联对端、远处 BX 无关联；
- T4 BX 接续三段式 + 平行线负样本：对侧穿过弧建接续、平行邻线
  不误接、重合 BX 建接续、同全局弧记 duplicate 不建边；
- T5 CZ07 回归（读 qa/stitch_pilot/stitch_result.json）：原三段
  全局弧同在一条路径序列、两条接续边 probable、序列不 confirmed、
  全局无 confirmed 序列、CZ07 弧不与平行邻线弧建接续；
- T6 节点挂弧：超最大关联距离 unattached 不强挂（结果 JSON 核对）。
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
edges, records = sp.bx_continuation_candidates(
    all_bx, all_arcs, assoc_all, arc_to_global, bboxes)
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

# ---------- T5/T6 CZ07 回归（结果 JSON）----------
res = json.loads((_PROJECT_ROOT / "qa/stitch_pilot/stitch_result.json")
                 .read_text(encoding="utf-8"))
cz_ids = set()
for ga in res["global_arcs"]:
    src = " ".join(ga["source_observations"])
    if ("T2_r03_c03:ARC001" in src or "T2_r02_c02:ARC112" in src
            or "tileA:ARC102" in src):
        cz_ids.add(ga["global_arc_id"])
check("T5 CZ07 三段全局弧齐", len(cz_ids) == 3)
seqs = [s for s in res["path_sequences"]
        if cz_ids <= set(s["global_arc_ids"])]
check("T5 三段同在一条路径序列", len(seqs) == 1)
if seqs:
    ce_ids = [c["id"] for c in seqs[0]["connections"]
              if c["kind"] == "continuation"]
    ce_by_id = {c["continuation_id"]: c
                for c in res["continuation_edges"]}
    check("T5 序列经两条 probable 接续边连通",
          len(ce_ids) == 2
          and all(ce_by_id[i]["status"] == "probable" for i in ce_ids))
    check("T5 序列状态不 confirmed 且有证据链",
          seqs[0]["sequence_status"] != "confirmed"
          and len(seqs[0]["evidence_chain"]) >= 5)
check("T5 全局无 confirmed 序列",
      all(s["sequence_status"] != "confirmed"
          for s in res["path_sequences"]))
check("T5 CZ07 弧不与组外弧建接续", all(
    {e["global_arc_a"], e["global_arc_b"]} <= cz_ids
    for e in res["continuation_edges"]
    if cz_ids & {e["global_arc_a"], e["global_arc_b"]}))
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

# ---------- T7 接续边全局去重（自家审查 Y-1）----------
def mk_edge(bx_a, ga, gb, status, dist):
    return {"bx_a": bx_a, "bx_b": None, "kind": "coincident_bx",
            "global_arc_a": ga, "global_arc_b": gb, "status": status,
            "status_reason": "r", "dist_units": dist, "supporting": []}


merged = sp._merge_continuation_edges([
    mk_edge("tileA:BX4", "GA060", "GA067", "candidate", 1.5),
    mk_edge("T2:BX1", "GA067", "GA060", "candidate", 0.8),
    mk_edge("tileA:BX9", "GA100", "GA101", "probable", 0.3),
    mk_edge("T2:BX9", "GA101", "GA100", "candidate", 0.4),
])
check("T7 同弧对两侧 BX 只出一条边", len(merged) == 2)
m67 = [e for e in merged
       if {e["global_arc_a"], e["global_arc_b"]} == {"GA060", "GA067"}][0]
check("T7 主边取距离最小、后到者入 supporting",
      m67["dist_units"] == 0.8 and len(m67["supporting"]) == 1
      and m67["supporting"][0]["bx_a"] == "tileA:BX4")
m100 = [e for e in merged
        if {e["global_arc_a"], e["global_arc_b"]} == {"GA100", "GA101"}][0]
check("T7 状态不一致取弱者并注明",
      m100["status"] == "candidate" and "取弱者" in m100["status_reason"])

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
sys.exit(1 if fails else 0)
