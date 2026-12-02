# -*- coding: utf-8 -*-
"""锚点检测 S4a（第四轮）：只吃无字图PNG像素+遮罩，不许import ezdxf。

用户指出骨架对所有线一视同仁，分不清哪些是分支路径。本步先在无字图上
找路径的锚点符号，S4只认连接锚点的线：
- N小圆：圆环围住的背景洞（面积700~920、圆度>=0.85、洞内无前景），
  环外骨架触碰>=1才算锚点；触碰=0的是C1覆盖圈（忽略计数）。
  直线穿过圆心的度数2圆（如val N72）洞被线劈开，本法漏检，报告注明。
- 连接器出线点⊙：外环洞面积520~680且洞内有内圈前景>=35px（双圈）；
  外环洞被触碰线打破时改认内圈小洞（面积170~230、圆度>=0.9）。
- IPS黑方块：实心方块的距离变换核（dist>=6.5、面积100~200、extent>=0.9），
  线条宽2px核dist仅~1，箭头核extent~0.5，均可分开。
- 接地眼片：与N同为空心圆单触碰，归入N类锚点（touch字段可分）。
参数全在config.py（ANCHOR_*），两块同参。bool转uint8给OpenCV。
"""
import math

import cv2
import numpy as np
from skimage.morphology import skeletonize

import config
import trace_tile


def _hole_candidates(fgb, skel, scale):
    """背景洞候选：不贴边的背景连通域，按面积/圆度/洞内前景/环外触碰出特征。"""
    H, W = fgb.shape
    bg = (~fgb).astype(np.uint8)
    n, lab, stats, cents = cv2.connectedComponentsWithStats(bg, connectivity=4)
    lo = min(config.ANCHOR_TERM_INNER_HOLE_AREA[0], config.ANCHOR_TERM_HOLE_AREA[0],
             config.ANCHOR_N_HOLE_AREA[0]) * scale * scale
    hi = max(config.ANCHOR_N_HOLE_AREA[1], config.ANCHOR_TERM_HOLE_AREA[1]) * scale * scale
    out = []
    for i in range(1, n):
        A = int(stats[i, cv2.CC_STAT_AREA])
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        if x == 0 or y == 0 or x + w >= W or y + h >= H:
            continue
        if A < lo or A > hi:
            continue
        cx, cy = float(cents[i][0]), float(cents[i][1])
        r = math.sqrt(A / math.pi)
        comp = (lab == i).astype(np.uint8)
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        P = cv2.arcLength(c, True)
        circ = 4 * math.pi * A / (P * P) if P else 0.0
        y0, y1 = max(int(cy - r - 20 * scale), 0), min(int(cy + r + 21 * scale), H)
        x0, x1 = max(int(cx - r - 20 * scale), 0), min(int(cx + r + 21 * scale), W)
        Y, X = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(X - cx, Y - cy)
        inner_fg = int((fgb[y0:y1, x0:x1] & (d < r * 0.92)).sum())
        ann = skel[y0:y1, x0:x1] & (d > r + 3 * scale) & (d < r + 16 * scale)
        nl, _ = cv2.connectedComponents(ann.astype(np.uint8), connectivity=8)
        out.append({"cx": cx, "cy": cy, "r": r, "area": A, "circ": float(circ),
                    "inner_fg": inner_fg, "touch": int(nl - 1)})
    return out


def _ips_cores(fgb, scale):
    """IPS黑方块：距离变换实心核。返回 [{cx,cy,area,w,h,extent,maxd}]。"""
    dist = cv2.distanceTransform(fgb.astype(np.uint8), cv2.DIST_L2, 5)
    core = (dist >= config.ANCHOR_IPS_CORE_DIST * scale).astype(np.uint8)
    n, lab, stats, cents = cv2.connectedComponentsWithStats(core, connectivity=8)
    out = []
    lo, hi = config.ANCHOR_IPS_CORE_AREA
    slo, shi = config.ANCHOR_IPS_SIDE
    for i in range(1, n):
        A = int(stats[i, cv2.CC_STAT_AREA])
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        if A < lo * scale * scale or A > hi * scale * scale:
            continue
        if not (slo * scale <= w <= shi * scale and slo * scale <= h <= shi * scale):
            continue
        extent = A / max(w * h, 1)
        if extent < config.ANCHOR_IPS_EXTENT_MIN:
            continue
        out.append({"cx": float(cents[i][0]), "cy": float(cents[i][1]), "area": A,
                    "w": w, "h": h, "extent": round(float(extent), 2),
                    "maxd": round(float(dist[lab == i].max()), 1)})
    return out


def detect_anchors(gray_notext, mask=None, scale=1.0):
    """S4a主检测。返回 (anchors, stats)。

    anchors: [{kind:'N'/'TERM'/'IPS', cx, cy, r, area, circ, inner_fg, touch, ...}]
    C1圈（N形洞但触碰=0）不进anchors，计数进stats['c1_ignored']。
    """
    fg = trace_tile.binarize(gray_notext, mask=mask)
    fg, _ = trace_tile.remove_small(
        fg, max(3, int(round(config.MIN_COMPONENT_PX * scale))))
    fgb = fg > 0
    skel = skeletonize(fgb)
    holes = _hole_candidates(fgb, skel, scale)
    s2 = scale * scale
    anchors, c1 = [], 0
    term_outer, term_inner = [], []
    for hc in holes:
        A = hc["area"] / s2
        if (config.ANCHOR_N_HOLE_AREA[0] <= A <= config.ANCHOR_N_HOLE_AREA[1]
                and hc["circ"] >= config.ANCHOR_N_CIRC_MIN
                and hc["inner_fg"] / s2 <= config.ANCHOR_N_INNER_FG_MAX):
            if hc["touch"] >= 1:
                anchors.append({"kind": "N", **{k: (round(v, 2) if isinstance(v, float) else v)
                                                for k, v in hc.items()}})
            else:
                c1 += 1
        elif (config.ANCHOR_TERM_HOLE_AREA[0] <= A <= config.ANCHOR_TERM_HOLE_AREA[1]
                and hc["circ"] >= config.ANCHOR_TERM_CIRC_MIN
                and hc["inner_fg"] / s2 >= config.ANCHOR_TERM_INNER_FG_MIN):
            term_outer.append(hc)
        elif (config.ANCHOR_TERM_INNER_HOLE_AREA[0] <= A <= config.ANCHOR_TERM_INNER_HOLE_AREA[1]
                and hc["circ"] >= config.ANCHOR_TERM_INNER_CIRC_MIN
                and hc["inner_fg"] == 0):
            term_inner.append(hc)
    # ⊙去重：外环洞优先，内圈小洞与外环洞同心（<10px）时丢弃
    for hc in term_outer:
        anchors.append({"kind": "TERM", **{k: (round(v, 2) if isinstance(v, float) else v)
                                           for k, v in hc.items()}})
    for hc in term_inner:
        if any(math.hypot(hc["cx"] - t["cx"], hc["cy"] - t["cy"]) < 10 * scale
               for t in term_outer):
            continue
        anchors.append({"kind": "TERM", **{k: (round(v, 2) if isinstance(v, float) else v)
                                           for k, v in hc.items()}})
    for core in _ips_cores(fgb, scale):
        anchors.append({"kind": "IPS", "cx": round(core["cx"], 1), "cy": round(core["cy"], 1),
                        "r": round(math.sqrt(core["area"] / math.pi), 1),
                        "area": core["area"], "circ": None, "inner_fg": None,
                        "touch": None, "core_w": core["w"], "core_h": core["h"],
                        "extent": core["extent"], "maxd": core["maxd"]})
    anchors.sort(key=lambda a: (a["cy"], a["cx"]))
    for i, a in enumerate(anchors):
        a["anchor_id"] = "A%03d" % (i + 1)
    stats = {"anchors_total": len(anchors),
             "n_circle": sum(1 for a in anchors if a["kind"] == "N"),
             "term": sum(1 for a in anchors if a["kind"] == "TERM"),
             "ips": sum(1 for a in anchors if a["kind"] == "IPS"),
             "c1_ignored": c1, "holes_examined": len(holes)}
    return anchors, stats


def anchor_truth_coverage(anchors, truth_path, bbox, px_per_unit):
    """S4a验收：真值关键节点（branch/terminal）25单位内有无锚点。

    只做验收统计，不改真值。返回 (coverage, missed_labels, per_node)。"""
    import json
    truth = json.loads(open(truth_path, encoding="utf-8").read())
    x1, y1, x2, y2 = bbox
    key = [n for n in truth["nodes"] if n["type"] in ("branch", "terminal")]
    per_node, missed = [], []
    for tn in key:
        px, py = (tn["x"] - x1) * px_per_unit, (y2 - tn["y"]) * px_per_unit
        best, bd = None, 1e18
        for a in anchors:
            d = math.hypot(a["cx"] - px, a["cy"] - py) / px_per_unit
            if d < bd:
                bd, best = d, a
        ok = bd <= config.MATCH_TOL_UNITS
        per_node.append({"label": tn["label"], "type": tn["type"],
                         "nearest_anchor": best["anchor_id"] if best else None,
                         "nearest_kind": best["kind"] if best else None,
                         "dist_units": round(bd, 1), "covered": bool(ok)})
        if not ok:
            missed.append(tn["label"])
    cov = (len(key) - len(missed)) / max(len(key), 1)
    return round(cov, 3), missed, per_node


def draw_anchor_overlay(gray, anchors, out_png, truth_path=None, bbox=None, px_per_unit=8.0):
    """锚点叠加图：N蓝圈、TERM红圈、IPS绿方；真值关键节点黄十字（验收对照）。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for a in anchors:
        cx, cy = int(a["cx"]), int(a["cy"])
        if a["kind"] == "N":
            cv2.circle(vis, (cx, cy), int(a["r"] + 6), (255, 0, 0), 3)
            cv2.putText(vis, a["anchor_id"], (cx + 20, cy - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 0), 2)
        elif a["kind"] == "TERM":
            cv2.circle(vis, (cx, cy), int(a["r"] + 6), (0, 0, 255), 3)
            cv2.putText(vis, a["anchor_id"], (cx + 20, cy - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
        else:
            cv2.rectangle(vis, (cx - 14, cy - 14), (cx + 14, cy + 14), (0, 180, 0), 3)
            cv2.putText(vis, a["anchor_id"], (cx + 18, cy - 18),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 180, 0), 2)
    if truth_path is not None and bbox is not None:
        import json
        truth = json.loads(open(truth_path, encoding="utf-8").read())
        x1, y1, x2, y2 = bbox
        for tn in truth["nodes"]:
            if tn["type"] not in ("branch", "terminal"):
                continue
            px, py = int((tn["x"] - x1) * px_per_unit), int((y2 - tn["y"]) * px_per_unit)
            cv2.drawMarker(vis, (px, py), (0, 200, 200), cv2.MARKER_CROSS, 40, 3)
            cv2.putText(vis, tn["label"], (px + 24, py + 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 160, 160), 2)
    cv2.imwrite(str(out_png), vis)
    return out_png
