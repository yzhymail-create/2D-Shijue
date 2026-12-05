# -*- coding: utf-8 -*-
"""绑定与参数化第二轮：只吃trace2逻辑图+OCR结果（需求R13/R24）。

相对首跑(bind.py)的改进：
- 编号绑定候选只留逻辑节点（收缩后），假节点大减，候选相近仍拒识；
- 度数2链合并：先绑N/IP标签，再把无标签的度数2逻辑节点串成工程段
  （带N/IP标签的度数2节点如N58/N7不合并，防误合并，需求R5）；
- IPS/C切段建分段点（Q8/Q9已定2026-12-05，需求v8 R34改版）；
  太远/太近弧端不切，只记段上位置；C1包覆物代码不切（Q1）；
- 长度绑定方向改用段两端连线方向（像素链无序，端点方向更稳），
  冲突不自动选，无字记未识别不写0（GPT问45）。

第五轮v4整改：
- R42长度双状态：OCR识别状态与长度绑定状态分开；Q11段长+mm已定
  （2026-12-05）但端头余量未确认，绑定最高只到候选绑定，禁止自动
  写确定段长、禁止标自动通过；候选记录含文字框/原文/置信度/
  候选边/距离/方向评分（投影点局部切线夹角）/竞争情况。
- R33三层模型：输出Connector/Port/Edge字段与唯一ID，连接器侧端点
  引用port_id；Port位置未确认（Q6）时关联边不标确定。
- R41：topology_kind=候选拓扑时全部节点/边状态封顶待确认。
"""
import math

import bind as bind1
import config
import semantics_q5q11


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
    logical = list(trace_res["logical_nodes"])  # 浅拷贝：切段要追加新节点，不改输入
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
    # 正式拓扑不切段（R41：切段只进候选拓扑，转工程确认人工，
    # 审查🟡-1）；正式模式下既有锚点切点不保护、随度数2合并剥离
    # 并记 pending（审查🟢R-3，防候选trace误配正式kind泄漏）。
    formal_no_cut = (topology_kind == "正式拓扑")
    if formal_no_cut:
        n_anchor_cut = sum(1 for n in logical if n.get("anchor_cut"))
        if n_anchor_cut:
            pending.append({"kind": "formal_anchor_cut_stripped",
                            "count": n_anchor_cut,
                            "note": "正式拓扑剥离锚点切点（R41）"})
    # ---- 度数2链合并（带标签节点+锚点切点受保护，审查🔴-1/🟢R-2）----
    protected = set(label_of.keys())
    if not formal_no_cut:
        protected |= {n["key"] for n in logical if n.get("anchor_cut")}
    keep_keys, arcs, n_merged = merge_degree2_chains(
        logical, arcs_all, protected)
    # ---- IPS/C切段建分段点（Q8/Q9已定2026-12-05，R34改版）----
    # 标签中心落在合并后弧上（距弧<=ANCHOR_ON_ARC_PX）且不近弧端
    # 时切弧，新节点绑该IPS/C标签；太远/太近端/C1不切，进on_segment
    # 记录（cut=False+原因）。切点坐标取弧上投影像素（线穿过处），
    # 标签中心另记在on_segment条目中（双存口径）。
    segment_point_cuts = []
    on_segment = []
    next_l = max([k[1] for k in (n["key"] for n in logical)
                  if k[0] == "L"], default=-1) + 1
    cut_tol = config.ANCHOR_ON_ARC_PX * scale
    # 标签先绑已有锚点切点（trace4 已切，审查🔴-1b）：标签中心
    # 距切点节点 <=LABEL_BIND_MAX_PX 且无竞争时只补标签不重切。
    anchor_cut_nodes = [n for n in logical
                        if n.get("anchor_cut")
                        and n.get("anchor_kind") in ("IPS", "C")
                        and n["key"] in keep_keys]
    bound_to_anchor = set()
    seen_cut_labels = set()
    anchor_bind_max = config.SEM_ANCHOR_LABEL_BIND_MAX_PX * scale
    if not formal_no_cut:
        for cat in ("IPS", "C"):
            for it in label_items[cat]:
                if not semantics_q5q11.is_segment_point_label(cat, it["normalized"]):
                    continue
                dists = sorted(
                    (math.hypot(it["cx"] - n["x"], it["cy"] - n["y"]), n["key"])
                    for n in anchor_cut_nodes
                    if n.get("anchor_kind") == cat and n["key"] not in label_of)
                if not dists or dists[0][0] > anchor_bind_max:
                    continue
                if len(dists) > 1 and dists[1][0] <= dists[0][0] * config.CANDIDATE_CLOSE_RATIO \
                        and dists[1][0] <= anchor_bind_max:
                    continue  # 两切点相近待确认（R24）
                key = dists[0][1]
                label_of[key] = (it["normalized"], cat, it)
                bound_to_anchor.add(id(it))
                seen_cut_labels.add(it["normalized"])
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None,
                    "dist_px": round(dists[0][0], 1),
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": True, "node_key": str(key),
                    "note": "绑到trace4锚点切点节点，不重复切（Q8/Q9）"})
    for cat in ("IPS", "C"):
        for it in label_items[cat]:
            if id(it) in bound_to_anchor:
                continue
            if it["normalized"] in seen_cut_labels:
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "同编号重复出现，不重复切段，待确认（审查🟢-6）"})
                continue
            seen_cut_labels.add(it["normalized"])
            if formal_no_cut:
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "正式拓扑不切段（R41），只记段上位置，转工程确认人工"})
                continue
            if not semantics_q5q11.is_segment_point_label(cat, it["normalized"]):
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "C1可能为包覆物代码（Q1），不作卡扣切段，待确认"})
                continue
            tol_it = (config.SEM_CLIP_LABEL_ON_ARC_PX * scale if cat == "C"
                      else cut_tol)
            node_xy = {n["key"]: (n["x"], n["y"]) for n in logical}
            hits = []
            for ai, a in enumerate(arcs):
                if a["keys"][0] == a["keys"][1]:
                    continue  # 环形弧不切（审查🟢R-5）
                hit = semantics_q5q11.find_cut_index(
                    a["pixels"], it["cx"], it["cy"], tol_it,
                    end_margin_px=max(1, int(config.SEM_CUT_END_MARGIN_PX * scale)),
                    start_xy=node_xy.get(a["keys"][0]))
                if hit is not None:
                    hits.append((hit[1], ai, hit[0]))
            hits.sort()
            # 两弧相近拒识不切（R24，审查🟡-2）
            ambiguous = (len(hits) > 1 and hits[1][0]
                         <= hits[0][0] * config.CANDIDATE_CLOSE_RATIO)
            best = hits[0] if hits and not ambiguous else None
            if best is None:
                best_arc, best_d, best_pi = None, 1e18, None
                for ai, a in enumerate(arcs):
                    d, pi2 = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
                    if d < best_d:
                        best_d, best_arc, best_pi = d, ai, pi2
                note = ("两弧相近待确认，不强选（R24）" if ambiguous
                        else "距弧超容差或太近弧端，未切段（Q8/Q9切段判据），只记段上位置")
                # 太近弧端不切时标签回绑弧端既有节点（卡扣在连接
                # 处，审查🟡-7）：投影点在排序链端边际内且端节点
                # 无标签时绑上，身份不丢。
                bound_end = None
                if not ambiguous and best_arc is not None and best_d <= tol_it:
                    arc0 = arcs[best_arc]
                    node_xy0 = {n["key"]: (n["x"], n["y"]) for n in logical}
                    ordered0 = semantics_q5q11.order_arc_pixels(
                        arc0["pixels"], start_xy=node_xy0.get(arc0["keys"][0]))
                    margin0 = max(1, int(config.SEM_CUT_END_MARGIN_PX * scale))
                    near_i = min(range(len(ordered0)), key=lambda i: (
                        (ordered0[i][1] - it["cx"]) ** 2
                        + (ordered0[i][0] - it["cy"]) ** 2))
                    # 按投影像素距两端节点坐标判端（审查🔴R-1），
                    # 不用链下标方向
                    py0, px0 = ordered0[near_i]
                    d_ends = []
                    for kk in arc0["keys"]:
                        ex, ey = node_xy0.get(kk, (px0, py0))
                        d_ends.append(math.hypot(px0 - ex, py0 - ey))
                    near_end = (near_i < margin0
                                or near_i > len(ordered0) - 1 - margin0)
                    if near_end:
                        bound_end = arc0["keys"][0] if d_ends[0] <= d_ends[1] \
                            else arc0["keys"][1]
                    if bound_end is not None and bound_end not in label_of:
                        label_of[bound_end] = (it["normalized"], cat, it)
                        note = "太近弧端不切，标签回绑弧端节点（连接处卡扣/IPS，Q9）"
                    elif bound_end is not None:
                        # 端节点已有编号（如 N），一节点一标签：不覆盖，
                        # 记冲突待确认（审查🔴R-1 探针同型）
                        pending.append({
                            "kind": "end_node_multi_label",
                            "node": str(bound_end),
                            "labels": [label_of[bound_end][0], it["normalized"]]})
                        note = "太近弧端不切，弧端节点已有编号，标签冲突待确认"
                        bound_end = None
                    else:
                        bound_end = None
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": best_arc,
                    "dist_px": round(best_d, 1) if best_arc is not None else None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "node_key": str(bound_end) if bound_end is not None else None,
                    "note": note})
                continue
            _, ai, pi = best
            arc = arcs[ai]
            node_xy = {n["key"]: (n["x"], n["y"]) for n in logical}
            ordered = semantics_q5q11.order_arc_pixels(
                arc["pixels"], start_xy=node_xy.get(arc["keys"][0]))
            py, px = ordered[pi]
            new_key = ("L", next_l)
            next_l += 1
            # 双坐标（R34，审查🟡-3）：线穿过处=弧上投影像素；
            # 实体中心 bind2 侧拿不到（OCR 文字中心不是实体中心），
            # 记 None 待锚点/眼圈检测补，不冒充。
            logical.append({"key": new_key, "kind": "J",
                            "y": float(py), "x": float(px),
                            "entity_center_px": None,
                            "on_line_px": [float(px), float(py)],
                            "n_junction_px": 0, "diameter_px": 0.0})
            label_of[new_key] = (it["normalized"], cat, it)
            k1, k2 = arc["keys"][0], arc["keys"][1]
            pa, pb = semantics_q5q11.split_arc_pixels(
                arc["pixels"], pi, start_xy=node_xy.get(arc["keys"][0]))
            arcs[ai:ai + 1] = [
                {"pixels": pa, "keys": [k1, new_key], "n_px": len(pa),
                 "spur": False},
                {"pixels": pb, "keys": [new_key, k2], "n_px": len(pb),
                 "spur": False}]
            keep_keys.add(new_key)
            segment_point_cuts.append({
                "label": it["normalized"], "category": cat,
                "node_key": str(new_key), "dist_px": round(best[0], 1),
                "arc_keys": [str(k1), str(k2)]})
            on_segment.append({
                "label": it["normalized"], "category": cat,
                "arc_index_at_cut": ai, "dist_px": round(best[0], 1),
                "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                "cut": True, "node_key": str(new_key),
                "note": "已切段建分段点（Q8/Q9已定2026-12-05）"})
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
            # Q5：汇合点是分支点；度数2带N编号是分段点（N58/N7）；
            # 度数<=1 带N编号 Q5 未覆盖→待确认（审查🟡-4）
            ntype = semantics_q5q11.judge_n_node(int(deg[k]), True)["kind"]
            status = "自动通过" if ntype != "待确认" else "待确认"
        elif lab and lab[1] in ("IPS", "C"):
            ntype, status = "分段点", "自动通过"  # Q8/Q9已定（候选拓扑下封顶待确认）
        elif n.get("anchor_cut") and n.get("anchor_kind") in ("IPS", "C"):
            # trace4 锚点切点未绑到 OCR 标签：仍是分段点，编号未识别
            ntype, status = "分段点", "待确认"
        elif lab and lab[1] == "IP":
            # Q6/Q7 未确认前端口恒待确认（开关接判据，审查🟢R-4）
            ntype = "连接器端口"
            status = ("自动通过" if (config.SEM_Q6_PORT_BASIS_CONFIRMED
                                     and config.SEM_Q7_PORT_COUNT_CONFIRMED)
                      else "待确认")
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
            "entity_center_px": n.get("entity_center_px"),
            "on_line_px": n.get("on_line_px"),
            "anchor_id": n.get("anchor_id"),
            "anchor_kind": n.get("anchor_kind"),
            "anchor_snapped": bool(n.get("anchor_snapped")),
            "anchor_cut": bool(n.get("anchor_cut")),
            "topology_kind": topology_kind,
        })
    # IPS/C段上记录已在切段步生成（on_segment，含cut标志），此处不重复
    _caliber = semantics_q5q11.length_caliber()  # Q11口径单点调用（审查🟢-1）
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
        # R42：Q11段长+mm已定但端头余量未确认，禁止自动确定段长/
        # 自动通过。length恒None（确定值），候选值单独存
        # length_candidate_value，状态最高候选绑定。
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
            # R42：length为确定段长，余量口径未确认前恒None；候选值另存
            "length": length, "length_candidate_value": length_candidate_value,
            "length_label_text": length_label_text,
            "length_source": lsrc, "length_status": lstat,
            "length_ocr_status": length_ocr_status,
            "length_candidates": length_candidates,
            "length_unit": _caliber["unit"],
            "length_caliber": _caliber["caliber"],
            "length_end_allowance_confirmed": _caliber["end_allowance_confirmed"],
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
                           "segment_point_cuts": segment_point_cuts,
                           "anchor_bound_cuts": len(bound_to_anchor),
                           "labels_bound": len(label_of),
                           "arcs_before_merge": len([a for a in arcs_all if not a["spur"]]),
                           "arcs_after_merge": len(arcs),
                           "connectors": len(connectors), "ports": len(ports),
                           "length_candidate_bound": sum(
                               1 for s in segments if s["length_status"] == "候选绑定")}}
