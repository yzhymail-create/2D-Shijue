# -*- coding: utf-8 -*-
"""绑定与参数化第二轮：只吃trace2逻辑图+OCR结果（需求R13/R24）。

相对首跑(bind.py)的改进：
- 编号绑定候选只留逻辑节点（收缩后），假节点大减，候选相近仍拒识；
- 度数2链合并：先绑N/IP标签，再把无标签的度数2逻辑节点串成工程段
  （带N/IP标签的度数2节点如N58/N7不合并，防误合并，需求R5）；
- IPS/C仍只记段上位置不切段（Q8/Q9未确认）；
- 长度绑定方向改用段两端连线方向（像素链无序，端点方向更稳），
  冲突不自动选，无字记未识别不写0（GPT问45）。

第五轮v4整改：
- R42长度双状态：OCR识别状态与长度绑定状态分开；Q11未确认前绑定最高
  只到候选绑定，禁止写确定段长、禁止标自动通过；候选记录含文字框/
  原文/置信度/候选边/距离/方向评分（投影点局部切线夹角）/竞争情况。
- R33三层模型：输出Connector/Port/Edge字段与唯一ID，连接器侧端点
  引用port_id；Port位置未确认（Q6）时关联边不标确定。
- R41：topology_kind=候选拓扑时全部节点/边状态封顶待确认。
"""
import math

import bind as bind1
import config


def _degrees(logical, arcs):
    """逻辑节点度数（关联弧数）。"""
    deg = {n["key"]: 0 for n in logical}
    for a in arcs:
        for k in a["keys"]:
            if k in deg:
                deg[k] += 1
    return deg


def merge_degree2_chains(logical, arcs, protected_keys):
    """度数2链合并：无标签逻辑分支节点（度数=2）串联两弧成一段。

    protected_keys为已绑N/IP标签的节点键，不合并。返回 (保留节点键集, 合并后弧, 合并数)。
    弧像素链直接拼接（叠加图按点绘制，不依赖像素顺序）。
    """
    node_by_key = {n["key"]: n for n in logical}
    arcs = [dict(a) for a in arcs if not a["spur"]]
    merged = 0
    while True:
        deg = {}
        adj = {}
        for ai, a in enumerate(arcs):
            for k in a["keys"]:
                deg[k] = deg.get(k, 0) + 1
                adj.setdefault(k, []).append(ai)
        target = None
        for k, d in deg.items():
            if d == 2 and k[0] == "L" and k not in protected_keys \
                    and len(adj[k]) == 2 and adj[k][0] != adj[k][1]:
                target = k
                break
        if target is None:
            break
        a1, a2 = arcs[adj[target][0]], arcs[adj[target][1]]
        others = []
        for a in (a1, a2):
            others += [k for k in a["keys"] if k != target]
        if len(others) != 2:
            break
        n = node_by_key[target]
        new_arc = {"pixels": a1["pixels"] + [(int(round(n["y"])), int(round(n["x"])))]
                   + a2["pixels"],
                   "keys": others, "n_px": a1["n_px"] + a2["n_px"] + 1, "spur": False}
        arcs = [a for i, a in enumerate(arcs) if i not in adj[target]] + [new_arc]
        merged += 1
    keep = set()
    for a in arcs:
        keep.update(a["keys"])
    return keep, arcs, merged


def _in_rects(cx, cy, rects):
    """点是否落在表格矩形内（长度候选排除表格数字，GPT问37）。"""
    if not rects:
        return False
    return any(x <= cx <= x + w and y <= cy <= y + h for (x, y, w, h) in rects)


def build_entities2(trace_res, ocr_items, px_per_unit, table_rects=None,
                    topology_kind="正式拓扑"):
    """建参数化实体（第二轮，第五轮按v4整改）。返回 dict + bind_stats。

    topology_kind："正式拓扑" 或 "候选拓扑（未确认语义）"（需求R41）。
    候选拓扑下全部节点/边状态封顶待确认，不生成确定边。"""
    scale = px_per_unit / 8.0
    logical = trace_res["logical_nodes"]
    arcs_all = trace_res["arcs"]
    pending = list(trace_res.get("text_breaks", []))
    # OCR分类（复用首跑分类器）
    classified = []
    for it in ocr_items:
        cat, norm = bind1.classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    # ---- 编号绑定：候选只留逻辑分支节点（kind=J），骨架端点不参与 ----
    # 端点多为断口/毛刺，混入候选会与真节点等距导致全拒识（首跑病灶④）；
    # IP端头⊙收缩后为度数1的逻辑分支节点，仍在候选内。
    cand = [(n["key"], n["y"], n["x"]) for n in logical if n["kind"] == "J"]
    label_of = {}
    label_items = {"IPS": [], "C": []}
    bind_max = config.LABEL_BIND_MAX_PX * scale
    for it in classified:
        cat = it["category"]
        if cat not in ("N", "IP", "IPS", "C"):
            continue
        if it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_label", "text": it["normalized"],
                            "confidence": it["confidence"], "cx": it["cx"], "cy": it["cy"]})
            continue
        if cat in ("IPS", "C"):
            label_items[cat].append(it)
            continue
        dists = sorted(((math.hypot(it["cx"] - x, it["cy"] - y), k) for k, y, x in cand))
        if not dists or dists[0][0] > bind_max:
            pending.append({"kind": "label_no_node", "text": it["normalized"],
                            "nearest_px": round(dists[0][0], 1) if dists else None})
            continue
        if len(dists) > 1 and dists[1][0] <= dists[0][0] * config.CANDIDATE_CLOSE_RATIO \
                and dists[1][0] <= bind_max:
            pending.append({"kind": "label_ambiguous_node", "text": it["normalized"],
                            "candidates": [str(dists[0][1]), str(dists[1][1])],
                            "dists_px": [round(dists[0][0], 1), round(dists[1][0], 1)]})
            continue
        key = dists[0][1]
        if key in label_of:
            pending.append({"kind": "node_multi_label", "node": str(key),
                            "labels": [label_of[key][0], it["normalized"]]})
            continue
        label_of[key] = (it["normalized"], cat, it)
    # ---- 度数2链合并（带标签节点受保护）----
    keep_keys, arcs, n_merged = merge_degree2_chains(
        logical, arcs_all, set(label_of.keys()))
    # 合并后度数
    deg = {}
    for a in arcs:
        for k in a["keys"]:
            deg[k] = deg.get(k, 0) + 1
    node_keys = [n["key"] for n in logical if n["key"] in keep_keys and deg.get(n["key"], 0) > 0]
    by_key = {n["key"]: n for n in logical}
    node_keys.sort(key=lambda k: bind1.px_to_drawing(by_key[k]["x"], by_key[k]["y"], px_per_unit))
    mid = {k: "ND%03d" % (i + 1) for i, k in enumerate(node_keys)}
    nodes = []
    for k in node_keys:
        n = by_key[k]
        dx, dy = bind1.px_to_drawing(n["x"], n["y"], px_per_unit)
        lab = label_of.get(k)
        if lab and lab[1] == "N":
            ntype, status = "分支点", "自动通过"
        elif lab and lab[1] == "IP":
            ntype, status = "连接器端口", "待确认"  # 接入点定义未确认Q6
        else:
            ntype, status = "待确认", "待确认"
        if topology_kind != "正式拓扑":
            status = "待确认"  # R41：候选拓扑不生成确定状态
        nodes.append({
            "machine_id": mid[k], "key": str(k), "kind": n["kind"],
            "drawing_label": lab[0] if lab else "未识别",
            "type": ntype, "status": status,
            "degree": int(deg[k]),
            "px": [round(float(n["x"]), 1), round(float(n["y"]), 1)],
            "drawing_xy": [round(dx, 1), round(dy, 1)],
            "name": "未识别",
            "junction_px_merged": n["n_junction_px"],
            "zone_diameter_px": n["diameter_px"],
            # 候选锚点溯源（R41）：正式拓扑恒None/False；候选拓扑记吸附/切弧来源
            "anchor_id": n.get("anchor_id"),
            "anchor_kind": n.get("anchor_kind"),
            "anchor_snapped": bool(n.get("anchor_snapped")),
            "anchor_cut": bool(n.get("anchor_cut")),
            "topology_kind": topology_kind,
        })
    # ---- IPS/C段上记录（绑最终段，不切段）----
    on_segment = []
    for cat in ("IPS", "C"):
        for it in label_items[cat]:
            best_arc, best_d = None, 1e18
            for ai, a in enumerate(arcs):
                d, _ = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
                if d < best_d:
                    best_d, best_arc = d, ai
            note = "语义未确认（Q8/Q9），只记录位置不切段"
            if it["normalized"] == "C1":
                note += "；C1可能为覆盖代码（Q1），与卡扣编号混淆待确认"
            on_segment.append({"label": it["normalized"], "category": cat,
                               "arc_index": best_arc, "dist_px": round(best_d, 1),
                               "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                               "note": note})
    # ---- 段表+长度绑定（R42双状态：OCR识别状态与绑定状态分开）----
    # 表格区内数字不作长度候选（GPT问37）；低置信数字进候选但绑定只到待确认。
    int_items = [it for it in classified if it["category"] == "INT"
                 and not _in_rects(it["cx"], it["cy"], table_rects)]
    for it in classified:
        if it["category"] == "INT" and it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_int", "text": it["normalized"],
                            "confidence": it["confidence"]})
    band = config.LENGTH_BAND_PX * scale
    # 先逐段收集候选（距离+投影点局部切线方向评分），再反算竞争情况
    seg_cands = []  # 每段 [(item, dist_px, angle_diff_deg)]
    for a in arcs:
        cands = []
        for it in int_items:
            d, idx = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
            if d <= band:
                ad = bind1.angle_diff(it["angle_deg"],
                                      bind1.arc_direction_deg(a["pixels"], idx))
                if ad <= config.LENGTH_ANGLE_MAX_DEG:
                    cands.append((it, round(d, 1), round(ad, 1)))
        seg_cands.append(cands)
    text_to_segs = {}  # id(item) -> [seg_id,...]（同一文字落多边=竞争）
    for ai, cands in enumerate(seg_cands):
        for it, _, _ in cands:
            text_to_segs.setdefault(id(it), []).append("SEG%03d" % (ai + 1))
    segments = []
    for ai, a in enumerate(arcs):
        keys = [k for k in a["keys"] if k in mid]
        seg_id = "SEG%03d" % (ai + 1)
        # R42：Q11未确认前禁止确定段长/自动通过。length恒None（确定值），
        # 候选值单独存length_candidate_value，状态最高候选绑定。
        length, lsrc, lstat = None, "未识别", "未识别"
        length_candidate_value, length_label_text = None, None
        length_ocr_status, length_candidates = "未认出", []
        cands = seg_cands[ai] if len(keys) == 2 else []
        for it, d, ad in cands:
            length_candidates.append({
                "text_box": it["box4"], "raw_text": it["text"],
                "normalized": it["normalized"], "confidence": it["confidence"],
                "ocr_status": "低置信待确认" if it["low_conf"] else "认出",
                "candidate_seg_id": seg_id, "dist_px": d,
                "direction_score_deg": ad,
                "competing_seg_ids": [s for s in text_to_segs.get(id(it), [])
                                      if s != seg_id],
            })
        if len(cands) == 1 and not cands[0][0]["low_conf"]:
            length_candidate_value = int(cands[0][0]["normalized"])
            length_label_text = cands[0][0]["text"]
            lsrc, lstat, length_ocr_status = "标注", "候选绑定", "认出"
        elif len(cands) == 1:
            lstat, length_ocr_status = "待确认", "低置信待确认"
            length_label_text = cands[0][0]["text"]
        elif len(cands) > 1:
            lstat = "待确认"
            length_ocr_status = ("认出" if any(not c[0]["low_conf"] for c in cands)
                                 else "低置信待确认")
            pending.append({"kind": "length_conflict", "arc_index": ai,
                            "values": [c[0]["normalized"] for c in cands]})
        length_ocr = ({"text": length_label_text,
                       "dist_px": length_candidates[0]["dist_px"],
                       "angle_diff_deg": length_candidates[0]["direction_score_deg"],
                       "confidence": length_candidates[0]["confidence"]}
                      if len(length_candidates) == 1 else
                      ({"conflict": [c["normalized"] for c in length_candidates]}
                       if length_candidates else None))
        pts = a["pixels"][::config.PATH_SAMPLE_STEP]
        if a["pixels"] and a["pixels"][-1] not in pts:
            pts = pts + [a["pixels"][-1]]
        segments.append({
            "seg_id": seg_id,
            "end_nodes": [mid[k] for k in keys],
            "end_keys": [str(k) for k in keys],
            "n_end_nodes": len(keys),
            # R42：length为确定段长，Q11未确认前恒None；候选值另存
            "length": length, "length_candidate_value": length_candidate_value,
            "length_label_text": length_label_text,
            "length_source": lsrc, "length_status": lstat,
            "length_ocr_status": length_ocr_status,
            "length_candidates": length_candidates,
            "length_unit": "未确认",
            "length_ocr": length_ocr,
            "pixel_chain_len": len(a["pixels"]),
            "path_px": [[int(x), int(y)] for y, x in pts],
            # v4：长度未确认+语义未确认，边不标确定/自动通过
            "status": "待确认",
            "topology_kind": topology_kind,
        })
        if len(keys) != 2:
            pending.append({"kind": "segment_end_count", "seg_id": segments[-1]["seg_id"],
                            "n_end_nodes": len(keys)})
    # ---- R33三层模型：Connector -> Port -> Edge ----
    # 每个绑到IP标签的节点建一个Connector+一个Port（位置依据Q6未确认，
    # 按候选拓扑的⊙锚点或逻辑节点位置暂记并标待确认）；同编号多处出现
    # 逐处建实体不合并、报冲突（R8）。Port关联边不标确定（R33/R41）。
    connectors, ports = [], []
    port_of_node = {}
    ip_label_nodes = {}
    for k in node_keys:
        lab = label_of.get(k)
        if lab and lab[1] == "IP":
            ip_label_nodes.setdefault(lab[0], []).append(k)
    for lab_text, ks in ip_label_nodes.items():
        if len(ks) > 1:
            pending.append({"kind": "connector_label_multi_place", "label": lab_text,
                            "nodes": [mid[k] for k in ks],
                            "note": "同编号多处出现，逐处建Connector不合并（R33/R8）"})
    seg_ids_by_node = {}
    for s in segments:
        for nid in s["end_nodes"]:
            seg_ids_by_node.setdefault(nid, []).append(s["seg_id"])
    ci = 0
    for k in node_keys:
        lab = label_of.get(k)
        if not (lab and lab[1] == "IP"):
            continue
        ci += 1
        n = by_key[k]
        nid = mid[k]
        dx, dy = bind1.px_to_drawing(n["x"], n["y"], px_per_unit)
        diam = float(n.get("diameter_px") or 0.0)
        half = diam / 2.0
        bbox_px = [round(float(n["x"]) - half, 1), round(float(n["y"]) - half, 1),
                   round(float(n["x"]) + half, 1), round(float(n["y"]) + half, 1)]
        bx1, by1 = bind1.px_to_drawing(bbox_px[0], bbox_px[3], px_per_unit)
        bx2, by2 = bind1.px_to_drawing(bbox_px[2], bbox_px[1], px_per_unit)
        conn_id = "CON%03d" % ci
        port_id = "PORT%03d" % ci
        basis = ("暂按测量点⊙（候选锚点%s，Q6未确认）" % n["anchor_id"]
                 if n.get("anchor_kind") == "TERM" else
                 "逻辑节点位置（骨架端头团中心，Q6未确认）")
        # 接入方向：关联段在该端处的局部切线（有像素证据时填）
        direction = None
        for s in segments:
            if nid in s["end_nodes"] and len(s["path_px"]) >= 2:
                p0 = s["path_px"][0] if s["end_nodes"][0] == nid else s["path_px"][-1]
                p1 = s["path_px"][1] if s["end_nodes"][0] == nid else s["path_px"][-2]
                direction = round(math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])), 1)
                break
        connectors.append({
            "connector_id": conn_id, "drawing_label": lab[0],
            "function_name": "未识别",
            "bbox_px": bbox_px,
            "bbox_drawing": [round(bx1, 1), round(by1, 1), round(bx2, 1), round(by2, 1)],
            "bbox_basis": "节点团直径（diameter_px），外形轮廓未单独检出",
            "port_ids": [port_id], "status": "待确认",
            "node_id": nid,
        })
        ports.append({
            "port_id": port_id, "connector_id": conn_id,
            "px": [round(float(n["x"]), 1), round(float(n["y"]), 1)],
            "drawing_xy": [round(dx, 1), round(dy, 1)],
            "position_basis": basis, "direction_deg": direction,
            "edge_ids": seg_ids_by_node.get(nid, []),
            "status": "待确认", "confirm_record": None,
            "node_id": nid,
        })
        port_of_node[nid] = port_id
    # Edge连接器侧端点引用port_id（R33），end_nodes保留兼容旧评价
    for s in segments:
        s["end_refs"] = [{"node_id": nid, "port_id": port_of_node.get(nid)}
                         for nid in s["end_nodes"]]
    return {"nodes": nodes, "segments": segments, "on_segment": on_segment,
            "connectors": connectors, "ports": ports,
            "pending": pending, "ocr_classified": classified,
            "mid": {str(k): v for k, v in mid.items()},
            "topology_kind": topology_kind,
            "bind_stats": {"degree2_merged": n_merged,
                           "labels_bound": len(label_of),
                           "arcs_before_merge": len([a for a in arcs_all if not a["spur"]]),
                           "arcs_after_merge": len(arcs),
                           "connectors": len(connectors), "ports": len(ports),
                           "length_candidate_bound": sum(
                               1 for s in segments if s["length_status"] == "候选绑定")}}
