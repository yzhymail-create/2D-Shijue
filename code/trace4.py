# -*- coding: utf-8 -*-
"""走廊追踪+锚点过滤 S4（第四轮建、第五轮按v4改门控、第六轮阶段3
加走廊约束）：骨架只在走廊（排板区-对象内部-表区，objects.py
给出）内算，骨架弧只认连接锚点的线。

v4门控（需求R41，GPT第四轮P0-1；v8 收窄）：Q6/Q7语义未确认前，
Port 候选锚点不得参与正式拓扑的确定边生成；Q5/Q8/Q9 判据已定
（2026-12-05），候选拓扑可按新判据吸附/切段标候选。本模块分两条路：
- build_formal_topology()：正式拓扑，只保留无锚点依赖的部分（trace3
  逻辑图原样，不吸附、不切段、不用锚点过滤），并注明语义未确认。
- filter_by_anchors()：候选拓扑观察（第四轮做法），吸附/切段/过滤结果
  一律标候选状态另存，不生成确定边，指标单独报，不覆盖正式拓扑。

候选拓扑在 trace3（无字图骨架收束）结果上做：
1. 锚点吸附：N/TERM锚点吸附半径内最近逻辑节点，节点位置改到锚点中心
   （⊙中心比骨架端点准，如IP83的⊙距端点163px）；IPS锚点切段建
   分段点（Q8已定2026-12-05：IPS=SPLICE，线段在此切开；太远/
   太近弧端不切，只记段上位置）。
2. 保留集：锚点节点 + 真分支点（度数>=3的逻辑分支节点）+ 边界端点
   （出框）+ 弱端头兜底（度数1且长弧连向保留集，⊙漏检时防误删）。
3. 弧过滤：两端都在保留集才保留；其余丢弃并逐条计数（连接器详图边框、
   卡扣符号、引线箭头、接地斜线内部的弧由此剔除）。
4. 未吸附TERM锚点落在保留弧上（距弧<=ANCHOR_ON_ARC_PX）时切弧建端头
   节点，锚点外侧的桩段（连向非保留集端点）丢弃。
不许import ezdxf；只吃trace3结果+锚点表。参数全在config.py。
"""
import copy
import math

import config
import semantics_q5q11
import trace3


def trace_corridor(gray_notext, corridor_mask, scale=1.0):
    """走廊约束追踪（第六轮阶段3，GPT第五轮复审P0-5）：骨架只在走廊内算。

    走廊遮罩由objects.detect_objects给出（全图 - 表区 - 对象内部
    像素 - 非排板区）。本函数把走廊遮罩交给trace3（无字图骨架
    收束，参数一字未改），对象内部线团在二值化阶段即被清零，
    不进骨架、不产生假端点/假分支。返回trace3结果，stats里
    补走廊像素账。正式/候选双拓扑仍由build_formal_topology /
    filter_by_anchors在此结果上分开生成（需求R41门控不变）。"""
    tr = trace3.trace3(gray_notext, mask=corridor_mask, scale=scale)
    tr["stats"]["corridor_mask_px"] = int((corridor_mask > 0).sum())
    tr["stats"]["corridor_px"] = int((corridor_mask == 0).sum())
    tr["stats"]["trace_scope"] = "走廊（排板区-对象内部-表区，objects.py）"
    return tr


def _degrees(logical, arcs):
    deg = {n["key"]: 0 for n in logical}
    for a in arcs:
        for k in a["keys"]:
            if k in deg:
                deg[k] += 1
    return deg


def _arc_len(a):
    return a["n_px"]


def build_formal_topology(trace_res):
    """正式拓扑（需求R41）：无锚点依赖部分原样保留。

    正式拓扑不许用候选锚点吸附/切段/过滤（转工程确认节点只许人工，
    R41），故本函数只深拷贝trace3逻辑图并标注门控状态；边状态在
    绑定层一律待确认，不生成确定边。Q5/Q8/Q9 判据已定只影响候选
    拓扑的吸附/切段判据，不改变本函数的无锚点口径。返回
    (trace_res副本, stats)。输入不改动。"""
    tr = copy.deepcopy(trace_res)
    stats = {
        "topology_kind": "正式拓扑",
        "anchor_used": False,
        "gate_note": "正式拓扑不使用候选锚点（不吸附/不切段/不过滤），"
                     "只保留无锚点依赖的骨架逻辑图；边不得标确定（R41）。"
                     "Q5/Q8/Q9判据已定（2026-12-05）只进候选拓扑；"
                     "Q6/Q7未确认，Port边不得标确定。",
        "arcs_total": len([a for a in tr["arcs"] if not a["spur"]]),
        "logical_nodes_total": len(tr["logical_nodes"]),
    }
    tr["formal_topology_stats"] = stats
    return tr, stats


def filter_by_anchors(trace_res, anchors, shape, scale=1.0):
    """候选拓扑观察（需求R41）：锚点吸附/切段/过滤，全部标候选状态。

    返回 (过滤后trace_res, filter_stats)。输入trace_res不改动（深拷贝）。
    本结果不得覆盖正式拓扑、不得生成确定边，指标单独报。"""
    tr = copy.deepcopy(trace_res)
    logical = tr["logical_nodes"]
    arcs = [a for a in tr["arcs"] if not a["spur"]]
    by_key = {n["key"]: n for n in logical}
    H, W = shape
    snap_px = config.ANCHOR_SNAP_PX * scale

    # ---- 1. 锚点吸附（N/TERM -> 最近逻辑分支节点）----
    snapped = []          # {anchor_id, kind, node_key, dist_px}
    anchor_of_node = {}   # node_key -> anchor
    used_anchor = set()
    cand_nodes = [n for n in logical if n["kind"] == "J"]
    pairs = []
    for a in anchors:
        if a["kind"] not in ("N", "TERM"):
            continue
        for n in cand_nodes:
            d = math.hypot(a["cx"] - n["x"], a["cy"] - n["y"])
            if d <= snap_px:
                pairs.append((d, a["anchor_id"], n["key"]))
    # TERM优先于N：⊙与卡扣圆相邻时（如IP83的⊙旁有C04卡扣圆），
    # 距离贪心会把节点给卡扣圆，⊙才是端头真位置，故TERM先吸附
    by_aid = {a["anchor_id"]: a for a in anchors}
    pairs.sort(key=lambda p: (0 if by_aid[p[1]]["kind"] == "TERM" else 1, p[0]))
    for d, aid, key in pairs:
        if aid in used_anchor or key in anchor_of_node:
            continue
        used_anchor.add(aid)
        anchor_of_node[key] = by_aid[aid]
        snapped.append({"anchor_id": aid, "kind": by_aid[aid]["kind"],
                        "node_key": str(key), "dist_px": round(d, 1)})
    for key, a in anchor_of_node.items():
        n = by_key[key]
        n["x"], n["y"] = float(a["cx"]), float(a["cy"])  # 位置改到锚点中心
        n["anchor_id"] = a["anchor_id"]
        n["anchor_kind"] = a["kind"]
        # v4：吸附只发生在候选拓扑，节点标候选依赖，不得进正式拓扑
        n["anchor_snapped"] = True
        n["topology_kind"] = "候选拓扑（未确认语义）"

    # ---- 2. 保留集 ----
    deg = _degrees(logical, arcs)
    keep = set(anchor_of_node.keys())
    branch_keys = {n["key"] for n in logical
                   if n["kind"] == "J" and deg.get(n["key"], 0) >= 3}
    keep |= branch_keys
    border_px = config.ANCHOR_BORDER_PX * scale
    border_keys = {n["key"] for n in logical
                   if n["x"] <= border_px or n["y"] <= border_px
                   or n["x"] >= W - 1 - border_px or n["y"] >= H - 1 - border_px}
    keep |= border_keys
    # 弱端头兜底：度数<=2逻辑节点（J或骨架端点E），经长弧连向保留集
    # （度数2多为长弧+短桩；IP23斜线端点是E类端点，只认J会误杀）
    weak_keys = set()
    weak_min = config.ANCHOR_WEAK_MIN_ARC_PX * scale
    for a in arcs:
        if _arc_len(a) < weak_min or len(a["keys"]) != 2:
            continue
        k1, k2 = a["keys"]
        for k, other in ((k1, k2), (k2, k1)):
            n = by_key.get(k)
            if n is not None and deg.get(k, 0) <= 2 \
                    and k not in keep and other in keep:
                weak_keys.add(k)
    keep |= weak_keys

    # ---- 3. 弧过滤 ----
    kept_arcs, dropped = [], []
    for a in arcs:
        bad = [k for k in a["keys"] if k not in keep]
        if len(a["keys"]) == 2 and not bad:
            kept_arcs.append(a)
        else:
            dropped.append({"keys": [str(k) for k in a["keys"]],
                            "n_px": a["n_px"],
                            "reason": "endpoint_not_anchor_or_branch",
                            "bad_keys": [str(k) for k in bad]})

    # ---- 4. 未吸附TERM锚点切弧 ----
    splits = []
    on_arc_px = config.ANCHOR_ON_ARC_PX * scale
    next_l = max([k[1] for k in by_key if k[0] == "L"], default=-1) + 1
    for a in anchors:
        if a["kind"] != "TERM" or a["anchor_id"] in used_anchor:
            continue
        # 切点定位走 semantics（沿路径排序+端边际，审查🔴-2/🟢-5）；
        # 两弧相近拒识不切（R24，审查🟡-2）
        hits = []
        for ai, arc in enumerate(kept_arcs):
            if arc["keys"][0] == arc["keys"][1]:
                continue  # 环形弧不切（审查🟢R-5）
            k1n = by_key[arc["keys"][0]]
            hit = semantics_q5q11.find_cut_index(
                arc["pixels"], a["cx"], a["cy"], on_arc_px,
                end_margin_px=max(1, int(config.SEM_CUT_END_MARGIN_PX * scale)),
                start_xy=(k1n["x"], k1n["y"]))
            if hit is not None:
                hits.append((hit[1], ai, hit[0]))
        hits.sort()
        if not hits:
            continue
        if len(hits) > 1 and hits[1][0] <= hits[0][0] * config.CANDIDATE_CLOSE_RATIO:
            continue  # 两弧相近待确认，不强选（R24）
        best = hits[0]
        _, ai, pi = best
        arc = kept_arcs[ai]
        new_key = ("L", next_l)
        next_l += 1
        k1n = by_key[arc["keys"][0]]
        ordered = semantics_q5q11.order_arc_pixels(
            arc["pixels"], start_xy=(k1n["x"], k1n["y"]))
        py, px = ordered[pi]
        new_node = {"key": new_key, "kind": "J", "y": float(a["cy"]), "x": float(a["cx"]),
                    "n_junction_px": 0, "diameter_px": 0.0, "member_clusters": [],
                    "entity_center_px": [round(float(a["cx"]), 1), round(float(a["cy"]), 1)],
                    "on_line_px": [float(px), float(py)],
                    "anchor_id": a["anchor_id"], "anchor_kind": "TERM",
                    "anchor_cut": True,  # v4：切弧建点只属候选拓扑
                    "topology_kind": "候选拓扑（未确认语义）"}
        logical.append(new_node)
        by_key[new_key] = new_node
        keep.add(new_key)
        k1, k2 = arc["keys"][0], arc["keys"][1]
        pa, pb = semantics_q5q11.split_arc_pixels(
            arc["pixels"], pi, start_xy=(k1n["x"], k1n["y"]))
        arc_a = {"pixels": pa, "keys": [k1, new_key],
                 "n_px": len(pa), "spur": False}
        arc_b = {"pixels": pb, "keys": [new_key, k2],
                 "n_px": len(pb), "spur": False}
        kept_arcs[ai:ai + 1] = [arc_a, arc_b]
        splits.append({"anchor_id": a["anchor_id"], "dist_px": round(best[0], 1),
                       "arc_keys": [str(k1), str(k2)]})
        used_anchor.add(a["anchor_id"])
    # 切弧后桩段清理：锚点外侧连向非保留集的短段在第3步已不存在（两端皆保留才进切弧），
    # 此处只统计切弧产生的段，不再二次过滤（防级联误删）。

    # ---- IPS锚点切段（Q8已定2026-12-05：IPS=SPLICE分段点）----
    # 落在保留弧上（距弧<=ANCHOR_ON_ARC_PX）且不近弧端时切弧建
    # 分段点节点；太远/太近端不切，只记段上位置（cut=False+原因）。
    ips_on_arc = []
    ips_splits = []
    if config.SEM_IPS_SEGMENT_POINT:
        for a in anchors:
            if a["kind"] != "IPS":
                continue
            hits = []
            for ai, arc in enumerate(kept_arcs):
                if arc["keys"][0] == arc["keys"][1]:
                    continue  # 环形弧不切（审查🟢R-5）
                k1n = by_key[arc["keys"][0]]
                hit = semantics_q5q11.find_cut_index(
                    arc["pixels"], a["cx"], a["cy"], on_arc_px,
                    end_margin_px=max(1, int(config.SEM_CUT_END_MARGIN_PX * scale)),
                    start_xy=(k1n["x"], k1n["y"]))
                if hit is not None:
                    hits.append((hit[1], ai, hit[0]))
            hits.sort()
            # 两弧相近拒识不切（R24，审查🟡-2）
            ambiguous = (len(hits) > 1 and hits[1][0]
                         <= hits[0][0] * config.CANDIDATE_CLOSE_RATIO)
            best = hits[0] if hits and not ambiguous else None
            if best is None:
                # 未切：记最近弧距离供复查（采样口径同旧版）
                best_d, best_ai = 1e18, None
                for ai, arc in enumerate(kept_arcs):
                    for (y, x) in arc["pixels"][::5]:
                        d = math.hypot(x - a["cx"], y - a["cy"])
                        if d < best_d:
                            best_d, best_ai = d, ai
                ips_on_arc.append({
                    "anchor_id": a["anchor_id"], "arc_index_at_cut": best_ai,
                    "dist_px": round(best_d, 1) if best_ai is not None else None,
                    "cut": False,
                    "reason": ("两弧相近待确认，不强选（R24）" if ambiguous
                               else "距保留弧超容差或太近弧端，不切（Q8切段判据）")})
                continue
            _, ai, pi = best
            arc = kept_arcs[ai]
            new_key = ("L", next_l)
            next_l += 1
            k1n = by_key[arc["keys"][0]]
            ordered = semantics_q5q11.order_arc_pixels(
                arc["pixels"], start_xy=(k1n["x"], k1n["y"]))
            py, px = ordered[pi]
            new_node = {"key": new_key, "kind": "J",
                        "y": float(a["cy"]), "x": float(a["cx"]),
                        "n_junction_px": 0, "diameter_px": 0.0,
                        "member_clusters": [],
                        "entity_center_px": [round(float(a["cx"]), 1),
                                             round(float(a["cy"]), 1)],
                        "on_line_px": [float(px), float(py)],
                        "anchor_id": a["anchor_id"], "anchor_kind": "IPS",
                        "anchor_cut": True,
                        "node_kind_semantic": "分段点",
                        "topology_kind": "候选拓扑（未确认语义）"}
            logical.append(new_node)
            by_key[new_key] = new_node
            keep.add(new_key)
            k1, k2 = arc["keys"][0], arc["keys"][1]
            pa, pb = semantics_q5q11.split_arc_pixels(
                arc["pixels"], pi, start_xy=(k1n["x"], k1n["y"]))
            arc_a = {"pixels": pa, "keys": [k1, new_key],
                     "n_px": len(pa), "spur": False}
            arc_b = {"pixels": pb, "keys": [new_key, k2],
                     "n_px": len(pb), "spur": False}
            kept_arcs[ai:ai + 1] = [arc_a, arc_b]
            ips_splits.append({"anchor_id": a["anchor_id"],
                               "dist_px": round(best[0], 1),
                               "arc_keys": [str(k1), str(k2)],
                               "node_key": str(new_key)})
            ips_on_arc.append({"anchor_id": a["anchor_id"], "arc_index_at_cut": ai,
                               "dist_px": round(best[0], 1), "cut": True,
                               "node_key": str(new_key)})
            used_anchor.add(a["anchor_id"])

    tr["arcs"] = kept_arcs
    tr["logical_nodes"] = logical
    deg2 = _degrees(logical, kept_arcs)
    # Q5 度数2保留清单：带 N 锚点且度数==2 的节点（N58/N7 类）
    n_degree2_retained = [
        str(k) for k, a in anchor_of_node.items()
        if a["kind"] == "N" and deg2.get(k, 0) == 2
        and semantics_q5q11.judge_n_node(2, True)["is_node"]]
    stats = {
        "topology_kind": "候选拓扑（未确认语义）",
        "gate_note": "Q5/Q8/Q9判据已定（2026-12-05）按新判据吸附/切段；"
                     "Q6/Q7未确认，Port边不生成确定边；本拓扑均为候选观察，"
                     "不得覆盖正式拓扑（R41）。",
        "n_degree2_retained": n_degree2_retained,
        "ips_splits": ips_splits,
        "anchors_snapped": snapped,
        "anchors_snapped_count": len(snapped),
        "anchors_unsnapped": [a["anchor_id"] for a in anchors
                              if a["kind"] in ("N", "TERM")
                              and a["anchor_id"] not in used_anchor],
        "branch_nodes_kept": len(branch_keys),
        "border_nodes_kept": len(border_keys),
        "weak_terminal_nodes": [str(k) for k in sorted(weak_keys, key=str)],
        "arcs_before_filter": len(arcs),
        "arcs_kept": len(kept_arcs),
        "arcs_dropped": len(dropped),
        "dropped_arcs": dropped,
        "term_on_arc_splits": splits,
        "ips_on_arc": ips_on_arc,
        "nodes_with_arcs_after": sum(1 for k, d in deg2.items() if d > 0),
    }
    tr["anchor_filter_stats"] = stats
    return tr, stats
