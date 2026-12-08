# -*- coding: utf-8 -*-
"""绑定与参数化：只吃骨架结果+OCR结果（需求R13/R24）。

- 编号字按前缀分类（N/IP/IPS/C），绑最近骨架点；两候选相近→待确认。
- IPS/C语义未确认：只记段上位置，不切段不建节点（Q8/Q9）。
- 长度字：纯整数、段带内、字向差<30°才绑；一段多字→冲突待确认，不自动选。
- 无字绑上→长度未识别，不写0不估算（GPT问45）。
"""
import math
import re

import numpy as np

import config

RE_N = re.compile(r"^N\d{1,3}$")
RE_IP = re.compile(r"^IP\d{1,3}[A-Z]?$")
RE_IPS = re.compile(r"^IPS\d{1,3}$")
RE_C = re.compile(r"^C\d{1,3}$")
RE_INT = re.compile(r"^\d{1,4}$")
RE_CJK = re.compile(r"[一-鿿]")


def classify(text):
    """OCR原文分类。返回 (类别, 归一化文本)。

    中文（Q4 已定 2026-12-06）：汉字数 >= config.FUNC_NAME_MIN_CJK
    且命中技术要求特征词（config.TECH_REQ_KEYWORDS，开关
    SEM_Q4_TECH_REQ_EXTRACT=False 时）归 TECHREQ——明确不提取、
    不参与绑定，只留分类证据；命中非功能标注词
    （config.FUNC_NAME_EXCLUDE_KEYWORDS）归 OTHER；其余归
    FUNCNAME（功能名候选），是否绑到连接器由 bind2 按近 IP
    标签+唯一性判据决定，绑不上保持未识别，不在此处猜。
    单汉字 OCR 碎片（汉字数不足下限）归 OTHER，不冒充功能名。
    中文归一化保留原文（去空格），不走 upper（汉字无大小写，
    混排英文如「前排USB充电模块」原样保留）。
    """
    raw = text.strip().replace(" ", "")
    t = raw.upper().replace("–", "-").replace("—", "-")
    if RE_IPS.match(t):
        return "IPS", t
    if RE_IP.match(t):
        return "IP", t
    if RE_N.match(t):
        return "N", t
    if RE_C.match(t):
        return "C", t
    if RE_INT.match(t):
        return "INT", t
    if len(RE_CJK.findall(raw)) >= config.FUNC_NAME_MIN_CJK:
        if not config.SEM_Q4_TECH_REQ_EXTRACT and \
                any(kw in raw for kw in config.TECH_REQ_KEYWORDS):
            return "TECHREQ", raw
        if any(kw in raw for kw in config.FUNC_NAME_EXCLUDE_KEYWORDS):
            return "OTHER", raw
        return "FUNCNAME", raw
    return "OTHER", t


def px_to_drawing(px, py, px_per_unit, bbox=None):
    """像素坐标->图纸坐标（图像y向下，图纸y向上）。bbox 必传（ACC-1：
    全局 config.BBOX 已删，默认 tileA 框曾让 65 块全错位）。"""
    if bbox is None:
        raise ValueError("px_to_drawing: bbox 必传，不许用全局默认值（ACC-1）")
    x1, y1, x2, y2 = bbox
    return (x1 + px / px_per_unit, y2 - py / px_per_unit)


def point_to_arc_dist(cx, cy, pixels):
    """点到弧像素链的最短距离（采样步长5提速）。返回 (距离, 最近像素下标)。"""
    best, bi = 1e18, 0
    step = 5 if len(pixels) > 200 else 1
    for i in range(0, len(pixels), step):
        y, x = pixels[i]
        d = (x - cx) ** 2 + (y - cy) ** 2
        if d < best:
            best, bi = d, i
    return math.sqrt(best), bi


def arc_direction_deg(pixels, idx, span=40):
    """弧在下标idx附近的走向角（度，-90~90）。"""
    i1 = max(0, idx - span)
    i2 = min(len(pixels) - 1, idx + span)
    y1, x1 = pixels[i1]
    y2, x2 = pixels[i2]
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    while ang > 90:
        ang -= 180
    while ang <= -90:
        ang += 180
    return ang


def angle_diff(a, b):
    """两方向角差（0~90，方向无正负）。"""
    d = abs(a - b) % 180
    return min(d, 180 - d)


def build_entities(trace_res, ocr_items, px_per_unit, bbox=None):
    """建参数化实体。返回 dict(nodes, segments, on_segment, pending, ocr_classified)。
    bbox 必传（ACC-1），不许读全局。"""
    if bbox is None:
        raise ValueError("build_entities: bbox 必传（ACC-1）")
    jclusters = trace_res["junction_clusters"]
    endpoints = trace_res["endpoints"]
    arcs = [a for a in trace_res["arcs"] if not a["spur"]]
    # 节点候选：分支簇 + 端点
    cand = []  # (key, y, x)
    for ci, (cy, cx, _) in enumerate(jclusters):
        cand.append((("J", ci), cy, cx))
    for ei, (ey, ex) in enumerate(endpoints):
        cand.append((("E", ei), float(ey), float(ex)))
    cand_xy = {k: (y, x) for k, y, x in cand}
    # 每候选的关联弧数（度数）
    degree = {k: 0 for k, _, _ in cand}
    for a in arcs:
        for k in a["keys"]:
            if k in degree:
                degree[k] += 1
    # OCR分类
    classified = []
    for it in ocr_items:
        cat, norm = classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    pending = []
    # 编号绑定
    label_of = {}   # node key -> (label, cat, ocr_item)
    on_segment = []  # IPS/C 段上记录
    for it in classified:
        cat = it["category"]
        if cat not in ("N", "IP", "IPS", "C"):
            continue
        if it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_label", "text": it["normalized"],
                            "confidence": it["confidence"], "cx": it["cx"], "cy": it["cy"]})
            continue
        # 最近两个候选
        dists = sorted(((math.hypot(it["cx"] - x, it["cy"] - y), k) for k, y, x in cand))
        if not dists or dists[0][0] > config.LABEL_BIND_MAX_PX:
            pending.append({"kind": "label_no_node", "text": it["normalized"],
                            "nearest_px": round(dists[0][0], 1) if dists else None})
            continue
        if len(dists) > 1 and dists[1][0] <= dists[0][0] * config.CANDIDATE_CLOSE_RATIO \
                and dists[1][0] <= config.LABEL_BIND_MAX_PX:
            pending.append({"kind": "label_ambiguous_node", "text": it["normalized"],
                            "candidates": [str(dists[0][1]), str(dists[1][1])],
                            "dists_px": [round(dists[0][0], 1), round(dists[1][0], 1)]})
            continue
        key = dists[0][1]
        if cat in ("IPS", "C"):
            # 语义未确认：记段上位置（绑最近弧），不建节点
            best_arc, best_d = None, 1e18
            for ai, a in enumerate(arcs):
                d, _ = point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
                if d < best_d:
                    best_d, best_arc = d, ai
            on_segment.append({"label": it["normalized"], "category": cat,
                               "arc_index": best_arc, "dist_px": round(best_d, 1),
                               "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                               "note": "语义未确认（Q8/Q9），只记录位置不切段"})
            continue
        if key in label_of:
            pending.append({"kind": "node_multi_label", "node": str(key),
                            "labels": [label_of[key][0], it["normalized"]]})
            continue
        label_of[key] = (it["normalized"], cat, it)
    # 节点表：只保留有弧关联的候选；机器编号按图纸坐标排序确定性生成
    node_keys = [k for k, _, _ in cand if degree.get(k, 0) > 0]
    node_keys.sort(key=lambda k: (px_to_drawing(cand_xy[k][1], cand_xy[k][0], px_per_unit, bbox)[0],
                                  px_to_drawing(cand_xy[k][1], cand_xy[k][0], px_per_unit, bbox)[1]))
    mid = {k: "ND%03d" % (i + 1) for i, k in enumerate(node_keys)}
    nodes = []
    for k in node_keys:
        y, x = cand_xy[k]
        dx, dy = px_to_drawing(x, y, px_per_unit, bbox)
        lab = label_of.get(k)
        if lab and lab[1] == "N":
            ntype, status = "分支点", "自动通过"
        elif lab and lab[1] == "IP":
            ntype, status = "连接器端头", "待确认"  # 接入点定义未确认Q6
        elif k[0] == "J":
            ntype, status = "待确认", "待确认"  # 无符号分支/交叉/团（R20）
        else:
            ntype, status = "待确认", "待确认"  # 无标注端点
        nodes.append({
            "machine_id": mid[k], "key": str(k),
            "drawing_label": lab[0] if lab else "未识别",
            "type": ntype, "status": status,
            "degree": int(degree[k]),
            "px": [round(float(x), 1), round(float(y), 1)],
            "drawing_xy": [round(dx, 1), round(dy, 1)],
            "name": "未识别",
        })
    # 段表：弧->段（两端节点）；长度绑定
    int_items = [it for it in classified if it["category"] == "INT" and not it["low_conf"]]
    low_ints = [it for it in classified if it["category"] == "INT" and it["low_conf"]]
    for it in low_ints:
        pending.append({"kind": "ocr_low_conf_int", "text": it["normalized"],
                        "confidence": it["confidence"]})
    segments = []
    for ai, a in enumerate(arcs):
        keys = [k for k in a["keys"] if k in mid]
        # 长度候选
        cands = []
        for it in int_items:
            d, idx = point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
            if d <= config.LENGTH_BAND_PX:
                ad = angle_diff(it["angle_deg"], arc_direction_deg(a["pixels"], idx))
                if ad <= config.LENGTH_ANGLE_MAX_DEG:
                    cands.append((it, round(d, 1), round(ad, 1)))
        if len(cands) == 1:
            length, lsrc, lstat = int(cands[0][0]["normalized"]), "标注", "自动通过"
            length_ocr = {"text": cands[0][0]["normalized"], "dist_px": cands[0][1],
                          "angle_diff_deg": cands[0][2], "confidence": cands[0][0]["confidence"]}
        elif len(cands) > 1:
            length, lsrc, lstat = None, "未识别", "待确认"
            length_ocr = {"conflict": [c[0]["normalized"] for c in cands]}
            pending.append({"kind": "length_conflict", "arc_index": ai,
                            "values": [c[0]["normalized"] for c in cands]})
        else:
            length, lsrc, lstat, length_ocr = None, "未识别", "未识别", None
        # 走向点列：抽稀到每20px一点
        pts = a["pixels"][::20]
        if a["pixels"][-1] not in pts:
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
            "pending": pending, "ocr_classified": classified, "mid": {str(k): v for k, v in mid.items()}}
