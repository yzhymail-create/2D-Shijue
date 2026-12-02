# -*- coding: utf-8 -*-
"""绑定与参数化第二轮：只吃trace2逻辑图+OCR结果（需求R13/R24）。

相对首跑(bind.py)的改进：
- 编号绑定候选只留逻辑节点（收缩后），假节点大减，候选相近仍拒识；
- 度数2链合并：先绑N/IP标签，再把无标签的度数2逻辑节点串成工程段
  （带N/IP标签的度数2节点如N58/N7不合并，防误合并，需求R5）；
- IPS/C仍只记段上位置不切段（Q8/Q9未确认）；
- 长度绑定方向改用段两端连线方向（像素链无序，端点方向更稳），
  冲突不自动选，无字记未识别不写0（GPT问45）。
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


def build_entities2(trace_res, ocr_items, px_per_unit, table_rects=None):
    """建参数化实体（第二轮）。返回与首跑同形的 dict + bind_stats。"""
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
            ntype, status = "连接器端头", "待确认"  # 接入点定义未确认Q6
        else:
            ntype, status = "待确认", "待确认"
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
    # ---- 段表+长度绑定（表格区内数字不作长度候选，GPT问37）----
    int_items = [it for it in classified if it["category"] == "INT" and not it["low_conf"]
                 and not _in_rects(it["cx"], it["cy"], table_rects)]
    for it in classified:
        if it["category"] == "INT" and it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_int", "text": it["normalized"],
                            "confidence": it["confidence"]})
    band = config.LENGTH_BAND_PX * scale
    segments = []
    for ai, a in enumerate(arcs):
        keys = [k for k in a["keys"] if k in mid]
        length, lsrc, lstat, length_ocr = None, "未识别", "未识别", None
        if len(keys) == 2:
            n1, n2 = by_key[keys[0]], by_key[keys[1]]
            seg_ang = math.degrees(math.atan2(n2["y"] - n1["y"], n2["x"] - n1["x"]))
            while seg_ang > 90:
                seg_ang -= 180
            while seg_ang <= -90:
                seg_ang += 180
            cands = []
            for it in int_items:
                d, _ = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
                if d <= band:
                    ad = bind1.angle_diff(it["angle_deg"], seg_ang)
                    if ad <= config.LENGTH_ANGLE_MAX_DEG:
                        cands.append((it, round(d, 1), round(ad, 1)))
            if len(cands) == 1:
                length, lsrc, lstat = int(cands[0][0]["normalized"]), "标注", "自动通过"
                length_ocr = {"text": cands[0][0]["normalized"], "dist_px": cands[0][1],
                              "angle_diff_deg": cands[0][2],
                              "confidence": cands[0][0]["confidence"]}
            elif len(cands) > 1:
                lstat = "待确认"
                length_ocr = {"conflict": [c[0]["normalized"] for c in cands]}
                pending.append({"kind": "length_conflict", "arc_index": ai,
                                "values": [c[0]["normalized"] for c in cands]})
        pts = a["pixels"][::config.PATH_SAMPLE_STEP]
        if a["pixels"] and a["pixels"][-1] not in pts:
            pts = pts + [a["pixels"][-1]]
        segments.append({
            "seg_id": "SEG%03d" % (ai + 1),
            "end_nodes": [mid[k] for k in keys],
            "end_keys": [str(k) for k in keys],
            "n_end_nodes": len(keys),
            "length": length, "length_source": lsrc, "length_status": lstat,
            "length_unit": "未确认",
            "length_ocr": length_ocr,
            "pixel_chain_len": len(a["pixels"]),
            "path_px": [[int(x), int(y)] for y, x in pts],
            "status": "自动通过" if (len(keys) == 2 and lstat == "自动通过") else "待确认",
        })
        if len(keys) != 2:
            pending.append({"kind": "segment_end_count", "seg_id": segments[-1]["seg_id"],
                            "n_end_nodes": len(keys)})
    return {"nodes": nodes, "segments": segments, "on_segment": on_segment,
            "pending": pending, "ocr_classified": classified,
            "mid": {str(k): v for k, v in mid.items()},
            "bind_stats": {"degree2_merged": n_merged,
                           "labels_bound": len(label_of),
                           "arcs_before_merge": len([a for a in arcs_all if not a["spur"]]),
                           "arcs_after_merge": len(arcs)}}
