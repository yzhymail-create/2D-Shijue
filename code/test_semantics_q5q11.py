# -*- coding: utf-8 -*-
"""Q5~Q11 语义定版正反例测试（2026-12-05，需求 v8；T11 为
2026-12-05 21:15-21:29 逐图确认 8 项定版，需求 v9）。

覆盖：
- T1 Q5 判节点：度数>=3 汇合是节点；度数2+N编号保留分段点
  （N58/N7）；度数2无编号是过路点（反例）；度数1无编号非节点（反例）。
- T2 切点定位：弧中点近距可切且两段拼回原弧；太远不切（反例）；
  太近弧端不切（反例）。
- T3 分段点标签：IPS/C 是分段点；C/C1 两种包覆物代码不是（反例）；
  N/IP 不是分段点标签（反例）。
- T4 长度口径：单位 mm、两点间段长、不含点外余量（已定）、确定
  长度不自动放行、状态上限候选绑定。
- T11 逐图确认 8 项（v9）：一点两名纯判据+bind2 链路（IP+IPS 同点
  只建一节点两名都记）；Q7 按实际小圈数判（0 圈待确认反例）；
  接地两种画法判据（其它形状反例）；眼圈竞争判据（GN002 数值
  拒识、双生弧切、超上限不切反例）。
- T5 trace4 候选拓扑 IPS 切段：合成弧+IPS 锚点切成两弧建分段点；
  IPS 太远不切（反例）；正式拓扑不切（门控不变）。
- T6 bind2 IPS 切段建实体：合成逻辑图+IPS15 标签建分段点节点、
  两段、单位 mm、确定长度仍 None；C1 不切（反例）；N58 度数2
  带标签不被合并（Q5 保留）。
- T7 check R5：N58 度数2 进保留清单不报失败；无编号分支点度数2
  报失败（反例）；分段点度数2 不报失败。
- T8 stitch 眼圈切段：合成全局弧+node_cuts 切成两子段、切点度数2、
  总长守恒；无 node_cuts 不切（对照）；切点近弧端不切（反例）。

运行：python3 code/test_semantics_q5q11.py
"""
import copy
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

import bind2
import check as check_mod
import config
import semantics_q5q11 as sem
import stitch_pilot
import trace4

PASS = []


def ok(cond, name):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


# ---- T1 Q5 ----
r = sem.judge_n_node(3, False)
ok(r["is_node"] and r["kind"] == "分支点", "T1 度数3汇合是分支点")
r = sem.judge_n_node(2, True)
ok(r["is_node"] and r["kind"] == "分段点", "T1 度数2+N编号保留分段点(N58/N7)")
r = sem.judge_n_node(2, False)
ok(not r["is_node"] and r["kind"] == "过路点", "T1 度数2无编号是过路点(反例)")
r = sem.judge_n_node(1, False)
ok(not r["is_node"], "T1 度数1无编号非节点(反例)")
r = sem.judge_n_node(5, True)
ok(r["is_node"] and r["kind"] == "分支点", "T1 度数5(N71)是分支点")

# ---- T2 切点 ----
pixels = [(100, x) for x in range(0, 201)]  # 水平弧 201px
hit = sem.find_cut_index(pixels, 100, 102, tol_px=24)
ok(hit is not None and hit[0] == 100, "T2 弧中点近距可切")
pa, pb = sem.split_arc_pixels(pixels, hit[0])
ok(len(pa) + len(pb) == len(pixels) + 1 and pa[-1] == pb[0],
   "T2 两段拼回原弧(切点共享)")
ok(sem.find_cut_index(pixels, 100, 200, tol_px=24) is None,
   "T2 太远不切(反例)")
ok(sem.find_cut_index(pixels, 2, 100, tol_px=24) is None,
   "T2 太近弧端不切(反例)")
ok(sem.find_cut_index([], 0, 0, tol_px=24) is None, "T2 空弧不切(反例)")

# ---- T3 分段点标签 ----
ok(sem.is_segment_point_label("IPS", "IPS15"), "T3 IPS15是分段点")
ok(sem.is_segment_point_label("C", "C67"), "T3 C67是分段点")
ok(not sem.is_segment_point_label("C", "C1"), "T3 C1包覆物代码不是分段点(反例)")
ok(not sem.is_segment_point_label("C", "C"), "T3 圈内C包覆物代码不是分段点(反例)")
ok(not sem.is_segment_point_label("N", "N6"), "T3 N不是分段点标签(反例)")
ok(not sem.is_segment_point_label("IP", "IP76"), "T3 IP不是分段点标签(反例)")

# ---- T4 长度口径 ----
lc = sem.length_caliber()
ok(lc["unit"] == "mm" and lc["caliber"] == "两点间段长", "T4 单位mm+两点间段长")
ok(lc["end_allowance_confirmed"] is True
   and lc["includes_end_allowance"] is False
   and lc["determined_allowed"] is False,
   "T4 不含点外余量已定、确定长度仍不自动放行")
ok(lc["max_status"] == "候选绑定", "T4 状态上限候选绑定")

# ---- T5 trace4 IPS 切段 ----
def _synthetic_trace():
    # 两逻辑节点 + 一条水平弧（像素链有序）
    logical = [
        {"key": ("L", 0), "kind": "J", "y": 100.0, "x": 0.0,
         "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
        {"key": ("L", 1), "kind": "J", "y": 100.0, "x": 200.0,
         "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    ]
    arcs = [{"pixels": [(100, x) for x in range(0, 201)],
             "keys": [("L", 0), ("L", 1)], "n_px": 201, "spur": False}]
    return {"logical_nodes": logical, "arcs": arcs}


anchors_ips = [{"anchor_id": "A_IPS15", "kind": "IPS", "cx": 100.0, "cy": 101.0}]
# 保留集需要锚点/分支/边界：把两端放边界上（x=0 与 x=200, shape 300x201）
tr_c, stats_c = trace4.filter_by_anchors(
    _synthetic_trace(), anchors_ips, (300, 201), scale=1.0)
ok(len(stats_c["ips_splits"]) == 1, "T5 IPS切段1次")
ok(len(tr_c["arcs"]) == 2, "T5 切后2弧")
ips_nodes = [n for n in tr_c["logical_nodes"] if n.get("anchor_kind") == "IPS"]
ok(len(ips_nodes) == 1 and ips_nodes[0].get("node_kind_semantic") == "分段点",
   "T5 IPS分段点节点建出")
ok(stats_c["ips_on_arc"][0]["cut"] is True, "T5 ips_on_arc记cut=True")

anchors_far = [{"anchor_id": "A_FAR", "kind": "IPS", "cx": 100.0, "cy": 250.0}]
tr_f, stats_f = trace4.filter_by_anchors(
    _synthetic_trace(), anchors_far, (300, 201), scale=1.0)
ok(len(stats_f["ips_splits"]) == 0 and len(tr_f["arcs"]) == 1,
   "T5 IPS太远不切(反例)")
ok(stats_f["ips_on_arc"][0]["cut"] is False, "T5 太远记cut=False")

tr_formal, _ = trace4.build_formal_topology(_synthetic_trace())
ok(len(tr_formal["arcs"]) == 1, "T5 正式拓扑不切(门控不变)")

# ---- T6 bind2 ----
def _ocr(text, cx, cy, conf=0.99):
    return {"text": text, "cx": cx, "cy": cy, "confidence": conf,
            "angle_deg": 0.0, "box4": [[cx - 5, cy - 5], [cx + 5, cy - 5],
                                       [cx + 5, cy + 5], [cx - 5, cy + 5]]}


trace_b = _synthetic_trace()
# N 标签绑两端（J 节点），IPS15 在弧中点上方 1px
ocr_items = [_ocr("N4", 0, 100), _ocr("N6", 200, 100), _ocr("IPS15", 100, 101),
             _ocr("25", 50, 110), _ocr("25", 150, 110)]
ent = bind2.build_entities2(trace_b, ocr_items, 8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
labels = {n["drawing_label"]: n for n in ent["nodes"]}
ok("IPS15" in labels and labels["IPS15"]["type"] == "分段点",
   "T6 IPS15分段点节点建出")
ok(len(ent["segments"]) == 2, "T6 切后2段")
ok(all(s["length_unit"] == "mm" for s in ent["segments"]), "T6 段单位mm")
ok(all(s["length"] is None for s in ent["segments"]),
   "T6 确定长度仍None(转确定须人工确认)")
ok(len(ent["bind_stats"]["segment_point_cuts"]) == 1, "T6 切段统计1次")

# C1 反例：C1 在弧中点不切
trace_c1 = _synthetic_trace()
ocr_c1 = [_ocr("N4", 0, 100), _ocr("N6", 200, 100), _ocr("C1", 100, 101)]
ent_c1 = bind2.build_entities2(trace_c1, ocr_c1, 8.0, bbox=config.TILEA_BBOX,
                               topology_kind="候选拓扑（未确认语义）")
ok(len(ent_c1["bind_stats"]["segment_point_cuts"]) == 0
   and len(ent_c1["segments"]) == 1, "T6 C1不切段(反例)")

# N58 度数2保留：三节点链 A-N58-B，N58 带标签不合并
logical58 = [
    {"key": ("L", 0), "kind": "J", "y": 100.0, "x": 0.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 1), "kind": "J", "y": 100.0, "x": 100.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 2), "kind": "J", "y": 100.0, "x": 200.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
]
arcs58 = [
    {"pixels": [(100, x) for x in range(0, 101)],
     "keys": [("L", 0), ("L", 1)], "n_px": 101, "spur": False},
    {"pixels": [(100, x) for x in range(100, 201)],
     "keys": [("L", 1), ("L", 2)], "n_px": 101, "spur": False},
]
trace58 = {"logical_nodes": logical58, "arcs": arcs58}
ocr58 = [_ocr("N6", 0, 100), _ocr("N58", 100, 100), _ocr("N7", 200, 100)]
ent58 = bind2.build_entities2(trace58, ocr58, 8.0, bbox=config.TILEA_BBOX,
                              topology_kind="候选拓扑（未确认语义）")
labels58 = {n["drawing_label"]: n for n in ent58["nodes"]}
ok("N58" in labels58 and labels58["N58"]["type"] == "分段点",
   "T6 N58度数2保留作分段点")
ok(len(ent58["segments"]) == 2, "T6 N58两侧2段未合并")

# ---- T7 check R5 ----
def _node(mid, label, ntype, degree):
    return {"machine_id": mid, "drawing_label": label, "type": ntype,
            "degree": degree, "key": "('L', 0)", "kind": "J"}


entities = {"nodes": [_node("ND001", "N58", "分段点", 2),
                      _node("ND002", "N6", "分支点", 3),
                      _node("ND003", "未识别", "分支点", 2),
                      _node("ND004", "C67", "分段点", 2)],
            "segments": []}
chk = check_mod.check_entities(entities)
ok("ND001(N58,deg=2)" in chk["R5_branch_degree"]["degree2_retained_q5"],
   "T7 N58进保留清单")
ok("ND004(C67,deg=2)" in chk["R5_branch_degree"]["degree2_retained_q5"],
   "T7 C67分段点进保留清单")
ok(chk["R5_branch_degree"]["bad"] == ["ND003(未识别,deg=2)"],
   "T7 无编号分支点度数2报失败(反例)")

# ---- T8 stitch 眼圈切段 ----
def _ga(gid, pts, ja, jb):
    return {"global_arc_id": gid, "points_drawing": pts,
            "end_a_global_junction": ja, "end_b_global_junction": jb,
            "rep_observation": "OBS1", "merge_status": "probable"}


def _gj(gid):
    return {"global_junction_id": gid, "merge_status": "probable"}


# 水平弧：图纸坐标 (0,0)-(25,0)，8px/单位 => 200px
pts = [(x / 8.0, 0.0) for x in range(0, 201)]
gas = [_ga("GA001", pts, "GJ001", "GJ002")]
gjs = [_gj("GJ001"), _gj("GJ002")]
topo0 = stitch_pilot.build_segment_topology(gas, gjs, [])
ok(len(topo0["arc_segments"]) == 1, "T8 无切点1子段(对照)")
topo1 = stitch_pilot.build_segment_topology(
    gas, gjs, [], node_cuts={"GA001": [(100.0, "GN001")]})
segs1 = topo1["arc_segments"]
ok(len(segs1) == 2, "T8 眼圈切点切成2子段")
ok(abs(sum(s["length_px"] for s in segs1) - 200.0) < 0.2, "T8 总长守恒")
ok(topo1["vertex_degree"].get("GN001") == 2, "T8 切点度数2保留")
ok(len(topo1["node_cut_vertices"]) == 1, "T8 切点清单1条")
topo2 = stitch_pilot.build_segment_topology(
    gas, gjs, [], node_cuts={"GA001": [(5.0, "GN002")]})
ok(len(topo2["arc_segments"]) == 1, "T8 切点近弧端不切(反例)")

# ---- T9 审查整改新增（2026-12-05 冷读 REVISE 后补）----
r = sem.judge_n_node(1, True)
ok(not r["is_node"] and r["kind"] == "待确认",
   "T9 度数1+N编号不判分段点(审查🟡-4反例)")

# U 形弧光栅序（np.nonzero 序）：左臂下行->底横->右臂上行，
# 左臂中点切，前段不得混入右臂像素（审查🔴-2）
u_pixels = ([(y, 0) for y in range(0, 101)]
            + [(100, x) for x in range(1, 201)]
            + [(y, 200) for y in range(99, -1, -1)])
u_raster = sorted(u_pixels)  # 光栅序（y,x）
hit_u = sem.find_cut_index(u_raster, 0, 50, tol_px=24)
pa_u, pb_u = sem.split_arc_pixels(u_raster, hit_u[0])
side_top = pa_u if (0, 0) in pa_u else pb_u
ok(all(x == 0 for (y, x) in side_top) and len(side_top) == 51,
   "T9 U形无序弧切分左臂上段不串右臂(审查🔴-2)")
ok(len(pa_u) + len(pb_u) == len(u_raster) + 1, "T9 U形两段拼回全弧")

# 链路：trace4 IPS 锚点切段 -> bind2（文字偏 60px，bind2 自身
# 量距切不动）分段点须存活且绑上标签（审查🔴-1）
tr_chain, _ = trace4.filter_by_anchors(
    _synthetic_trace(), anchors_ips, (300, 201), scale=1.0)
ocr_chain = [_ocr("N4", 0, 100), _ocr("N6", 200, 100),
             _ocr("IPS15", 100, 160)]
ent_chain = bind2.build_entities2(
    tr_chain, ocr_chain, 8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
labels_chain = {n["drawing_label"]: n for n in ent_chain["nodes"]}
ok("IPS15" in labels_chain and labels_chain["IPS15"]["type"] == "分段点",
   "T9 链路IPS分段点存活并绑标签(审查🔴-1)")
ok(len(ent_chain["segments"]) == 2, "T9 链路切后2段未被合并撤销")

# 正式拓扑 bind2 不切段（审查🟡-1）
trace_formal_b = _synthetic_trace()
ocr_formal = [_ocr("N4", 0, 100), _ocr("N6", 200, 100),
              _ocr("IPS15", 100, 101)]
ent_formal = bind2.build_entities2(trace_formal_b, ocr_formal, 8.0, bbox=config.TILEA_BBOX,
                                   topology_kind="正式拓扑")
ok(len(ent_formal["segments"]) == 1
   and len(ent_formal["bind_stats"]["segment_point_cuts"]) == 0,
   "T9 正式拓扑bind2不切段(审查🟡-1反例)")

# stitch：vertex_members 含 GN 切点 + 双切点（审查🟡-5/🟡-8）
ok(topo1["vertex_members"].get("GN001") == ["GN001"],
   "T9 vertex_members含GN切点(审查🟡-5)")
topo3 = stitch_pilot.build_segment_topology(
    gas, gjs, [], node_cuts={"GA001": [(60.0, "GN001"), (140.0, "GN003")]})
ok(len(topo3["arc_segments"]) == 3
   and abs(sum(s["length_px"] for s in topo3["arc_segments"]) - 200.0) < 0.2,
   "T9 同弧双切点3子段总长守恒")
ok(any(nc["global_node_id"] == "GN002" and nc["merged_with_existing"]
       for nc in topo2["node_cut_vertices"]),
   "T9 近端眼圈并入弧端有记录(审查🟡-7)")

# ---- T10 复审整改新增（2026-12-05 第二轮 REVISE 后补）----
# 几何归属：bind2 切后每段 path_px 落在自家两端之间（审查🔴R-1）
trace_g = _synthetic_trace()
ocr_g = [_ocr("N4", 0, 100), _ocr("N6", 200, 100), _ocr("IPS15", 60, 101)]
ent_g = bind2.build_entities2(trace_g, ocr_g, 8.0, bbox=config.TILEA_BBOX,
                              topology_kind="候选拓扑（未确认语义）")
node_x = {n["machine_id"]: n["px"][0] for n in ent_g["nodes"]}
attr_ok = True
for s in ent_g["segments"]:
    xs = [p[0] for p in s["path_px"]]
    lo = min(node_x[s["end_nodes"][0]], node_x[s["end_nodes"][1]]) - 1
    hi = max(node_x[s["end_nodes"][0]], node_x[s["end_nodes"][1]]) + 1
    if not (lo <= min(xs) and max(xs) <= hi):
        attr_ok = False
ok(attr_ok and len(ent_g["segments"]) == 2,
   "T10 切后段几何归属自家两端(审查🔴R-1)")

# 近端回绑落点：C67 文字在 x=2 近左端，应绑左端节点（审查🔴R-1；
# 两端不放 N 标签，否则一节点一标签先占位）
trace_nb = _synthetic_trace()
ocr_nb = [_ocr("C67", 2, 101)]
ent_nb = bind2.build_entities2(trace_nb, ocr_nb, 8.0, bbox=config.TILEA_BBOX,
                               topology_kind="候选拓扑（未确认语义）")
rec_nb = [o for o in ent_nb["on_segment"] if o["label"] == "C67"]
left_key = None
for n in ent_nb["nodes"]:
    if n["px"][0] == 0.0:
        left_key = n["key"]
ok(rec_nb and rec_nb[0].get("node_key") == left_key,
   "T10 近端回绑落左端节点(审查🔴R-1)")

# 竞争拒识：两条平行弧距 10px，IPS 文字居中不切（审查🟡R-5）
logical_p = [
    {"key": ("L", 0), "kind": "J", "y": 100.0, "x": 0.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 1), "kind": "J", "y": 100.0, "x": 200.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 2), "kind": "J", "y": 110.0, "x": 0.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 3), "kind": "J", "y": 110.0, "x": 200.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
]
arcs_p = [
    {"pixels": [(100, x) for x in range(0, 201)],
     "keys": [("L", 0), ("L", 1)], "n_px": 201, "spur": False},
    {"pixels": [(110, x) for x in range(0, 201)],
     "keys": [("L", 2), ("L", 3)], "n_px": 201, "spur": False},
]
ent_p = bind2.build_entities2(
    {"logical_nodes": logical_p, "arcs": arcs_p},
    [_ocr("IPS15", 100, 105)], 8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
ok(len(ent_p["bind_stats"]["segment_point_cuts"]) == 0,
   "T10 两弧相近拒识不切(审查🟡R-5反例)")

# 断链弧不切（审查🟡R-1）
gap_pixels = ([(100, x) for x in range(0, 100)]
              + [(100, x) for x in range(110, 201)])
ok(sem.find_cut_index(gap_pixels, 50, 101, tol_px=24) is None,
   "T10 断链弧不切(审查🟡R-1反例)")

# stitch 切点与既有 VJ 重合不重复切（审查🟡R-5）：用 CE 造 VJ
# 需接续边，合成较繁；此处验 node_cuts 两同位置 GN 只切一次
topo_dup = stitch_pilot.build_segment_topology(
    gas, gjs, [], node_cuts={"GA001": [(100.0, "GN001"), (102.0, "GN004")]})
ok(len(topo_dup["arc_segments"]) == 2
   and any(nc["global_node_id"] == "GN004" and nc["merged_with_existing"]
           for nc in topo_dup["node_cut_vertices"]),
   "T10 两切点snap内重合只切一次(审查🟡R-5)")

# ---- T11 逐图确认 8 项定版（2026-12-05 21:15-21:29，需求 v9）----
# 一点两名纯判据：IP+IPS 异类同点 alias；同类两名 conflict（反例）
v_alias = sem.merge_point_labels(("IP21", "IP"), ("IPS04", "IPS"))
ok(v_alias["action"] == "alias" and v_alias["labels"] == ["IP21", "IPS04"],
   "T11 IP21/IPS04一点两名alias")
v_conf = sem.merge_point_labels(("N4", "N"), ("N6", "N"))
ok(v_conf["action"] == "conflict", "T11 同类两名冲突待确认(反例)")
ok(sem.merge_point_labels(("N4", "N"), ("IPS04", "IPS"))["action"] == "conflict",
   "T11 N+IPS异类未定组合冲突(双审反例)")
ok(sem.merge_point_labels(("IPS04", "IPS"), ("C67", "C"))["action"] == "conflict",
   "T11 IPS+C异类未定组合冲突(双审反例)")
ok(sem.merge_point_labels(("IPS04", "IPS"), ("IP21", "IP"))["action"] == "alias",
   "T11 IPS+IP反序仍alias")
ok(sem.merge_point_labels(None, ("IP21", "IP"))["action"] == "bind",
   "T11 无旧名直接绑")

# 一点两名链路：端头节点同时绑 IP21 与 IPS04，只建一个节点两名都记。
# 合成：单弧 A-B，B 端绑 IP21，IPS04 标签落在 B 端附近（太近弧端
# 回绑路径）——B 只建一节点，labels 含两名，段数仍 1。
logical_2n = [
    {"key": ("L", 0), "kind": "J", "y": 100.0, "x": 0.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 1), "kind": "J", "y": 100.0, "x": 200.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
]
arcs_2n = [{"pixels": [(100, x) for x in range(0, 201)],
            "keys": [("L", 0), ("L", 1)], "n_px": 201, "spur": False}]
ent_2n = bind2.build_entities2(
    {"logical_nodes": logical_2n, "arcs": arcs_2n},
    [_ocr("N4", 0, 100), _ocr("IP21", 200, 100), _ocr("IPS04", 198, 101)],
    8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
two_name = [n for n in ent_2n["nodes"] if len(n.get("labels", [])) == 2]
ok(len(two_name) == 1 and set(two_name[0]["labels"]) == {"IP21", "IPS04"}
   and two_name[0]["alias_labels"] == ["IPS04"],
   "T11 IP+IPS同点只建一节点两名都记")
ok(len(ent_2n["segments"]) == 1
   and ent_2n["bind_stats"]["two_name_nodes"] == 1,
   "T11 一点两名不重复切段")
ok(any(p["kind"] == "node_two_names" for p in ent_2n["pending"]),
   "T11 一点两名留痕审计")
ok(any(n.get("also_segment_point") for n in ent_2n["nodes"]),
   "T11 副名IPS分段点角色不丢")
ok(ent_2n["segments"][0]["length_includes_end_allowance"] is False,
   "T11 段记录带不含余量口径值")
ok(ent_2n["ports"] and "未见小圈" in ent_2n["ports"][0]["port_count_basis"]
   and "无小圈待确认" in ent_2n["ports"][0]["position_basis"],
   "T11 无TERM锚点Port依据=无小圈待确认(复审R-1)")
# TERM 锚点节点：basis 记小圈圆心 + 现场判断
logical_term = copy.deepcopy(logical_2n)
for _n in logical_term:
    if _n["key"] == ("L", 1):
        _n["anchor_kind"] = "TERM"
        _n["anchor_id"] = "ANC_TEST"
ent_term = bind2.build_entities2(
    {"logical_nodes": logical_term, "arcs": arcs_2n},
    [_ocr("N4", 0, 100), _ocr("IP21", 200, 100)],
    8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
ok(ent_term["ports"] and "小圈⊙圆心" in ent_term["ports"][0]["position_basis"]
   and "现场判断" in ent_term["ports"][0]["port_count_basis"],
   "T11 TERM锚点Port依据=圆心+现场判断(复审R-1)")
# 第二副名同类冲突：同端点再落 IPS05 不得吞进副名（双审🔴）
ent_2n2 = bind2.build_entities2(
    {"logical_nodes": logical_2n, "arcs": arcs_2n},
    [_ocr("N4", 0, 100), _ocr("IP21", 200, 100), _ocr("IPS04", 198, 101),
     _ocr("IPS05", 197, 99)],
    8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
node_2n2 = [n for n in ent_2n2["nodes"] if "IP21" in n.get("labels", [])]
ok(len(node_2n2) == 1 and set(node_2n2[0]["labels"]) == {"IP21", "IPS04"}
   and any(p["kind"] == "end_node_multi_label" for p in ent_2n2["pending"]),
   "T11 第二IPS同类冲突不吞(双审反例)")
# N+IPS 端节点回绑冲突：N 主名节点落 IPS 标签走冲突不 alias
ent_nips = bind2.build_entities2(
    {"logical_nodes": logical_2n, "arcs": arcs_2n},
    [_ocr("N4", 0, 100), _ocr("N6", 200, 100), _ocr("IPS04", 198, 101)],
    8.0, bbox=config.TILEA_BBOX, topology_kind="候选拓扑（未确认语义）")
ok(all(len(n.get("labels", [])) <= 1 for n in ent_nips["nodes"])
   and any(p["kind"] == "end_node_multi_label" for p in ent_nips["pending"]),
   "T11 N+IPS回绑冲突不alias(双审反例)")

# Q7 判法：按实际小圈数，0 圈待确认（反例）；1 圈 1 点（N11→IP65 例）
ok(sem.judge_ip_port_count(1)["port_count"] == 1, "T11 Q7一小圈一点")
ok(sem.judge_ip_port_count(2)["port_count"] == 2, "T11 Q7两小圈两点(现场判)")
ok(sem.judge_ip_port_count(0)["status"] == "待确认",
   "T11 Q7无小圈待确认不猜(反例)")

# 接地两种画法：圆环认孔心、小圈认圆心；其它形状不判（反例）
ok(sem.judge_ground_endpoint("ring_terminal")["basis"] == "M6圆环孔心",
   "T11 接地圆环认孔心(N55→G-FM-1_T1)")
ok(sem.judge_ground_endpoint("small_circle")["basis"] == "小圈圆心",
   "T11 接地小圈认圆心(N17→G-FM-3_T2)")
ok(not sem.judge_ground_endpoint("clip_eyelet")["is_ground_endpoint"],
   "T11 卡扣眼不是接地(反例)")

# 眼圈竞争判据：GN002 实测数值（dist 2.028/2.037、投影点距 2.85、
# attach 上限 3.0、ratio 1.5、twin 0.375）拒识；双生弧重合切；
# 最近弧明确切；超上限不切（反例）
_am = config.STITCH_NODE_ATTACH_MAX_UNITS
_cr = config.CANDIDATE_CLOSE_RATIO
_tt = config.STITCH_CURVE_CHAMFER_MAX_PX / 8.0
v_gn002 = sem.judge_eyelet_cut(2.028, 2.037, 2.85, _am, _cr, _tt)
ok(not v_gn002["cut"], "T11 GN002两弧竞争拒识(残留数值)")
ok(sem.judge_eyelet_cut(2.028, 2.037, 0.2, _am, _cr, _tt)["cut"],
   "T11 双生弧投影重合切最近弧")
ok(sem.judge_eyelet_cut(0.5, 2.9, 2.0, _am, _cr, _tt)["cut"],
   "T11 最近弧明确切段")
ok(not sem.judge_eyelet_cut(3.5, None, None, _am, _cr, _tt)["cut"],
   "T11 眼距弧超上限不切(反例)")

failed = [n for n, p in PASS if not p]
print("== %d/%d passed ==" % (len(PASS) - len(failed), len(PASS)))
sys.exit(1 if failed else 0)
