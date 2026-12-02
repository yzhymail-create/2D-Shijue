# -*- coding: utf-8 -*-
"""骨架追踪第二轮：只吃PNG像素+遮罩+OCR文字框（需求R13/R22）。

相对首跑(trace_tile.py)的四项改进之三：
1. 文字剔除：骨架前用OCR旋转框擦除文字笔画；擦除区附近的骨架端点
   记为文字擦除断口待确认，不自动桥接（断口清单随结果返回）。
2. 符号团过滤+收束：骨架连通域按填充率/分支密度判符号团（连接器外形、
   接地影线、图标）整团剔除并记录；分支簇间短弧收缩为逻辑节点，
   N圈/IPS方块/测量点⊙的环内短弧由此并成一点。
3. 度数2链合并在bind2中做（须先绑N/IP标签，带标签的度数2节点不合并）。
不许import ezdxf。bool一律转uint8后给OpenCV（Windows约束）。
像素阈值均为8px/单位基准，scale=px_per_unit/8线性缩放。
"""
import cv2
import numpy as np
from skimage.morphology import skeletonize

import config
import trace_tile


def erase_text(fg, ocr_items, scale=1.0):
    """按OCR四点框擦除文字笔画。返回 (擦除后fg, 擦除掩膜uint8)。

    框绕中心放大TEXT_ERASE_EXPAND倍再膨胀TEXT_ERASE_PAD_PX，
    保证笔画残边清掉；路径穿过文字区会被擦断，断口在trace2中记待确认。
    """
    erase = np.zeros(fg.shape, dtype=np.uint8)
    for it in ocr_items:
        box = np.array(it["box4"], dtype=np.float32)
        c = box.mean(axis=0)
        box2 = c + (box - c) * config.TEXT_ERASE_EXPAND
        cv2.fillPoly(erase, [box2.astype(np.int32)], 255)
    pad = max(1, int(round(config.TEXT_ERASE_PAD_PX * scale)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * pad + 1, 2 * pad + 1))
    erase = cv2.dilate(erase, kernel)
    out = fg.copy()
    out[erase > 0] = 0
    return out, erase


def filter_blob_components(skel_u8, deg, scale=1.0):
    """剔除符号团骨架连通域。返回 (过滤后骨架, 团块清单, 剔除小域数)。

    判据（任一命中即团，团内不建节点，需求方案第3节第3条）：
    - 骨架像素数 < MIN_SKEL_COMP_PX（小圈/碎片）；
    - 填充率 > BLOB_FILL_MAX 且 (分支像素>BLOB_JPX_MIN 或 端点>BLOB_EP_MIN)
      （连接器外形、接地影线等紧凑团块；细长线束域填充率低不误伤）；
    - 分支像素密度 > BLOB_JDENSITY_MAX（图标内部密分支）。
    简单线形域（分支像素少且端点<=2）不按填充率剔除，防误伤短直段。
    """
    n, labels, stats, _ = cv2.connectedComponentsWithStats(
        (skel_u8 > 0).astype(np.uint8), connectivity=8)
    jmask = ((deg >= 3) & (skel_u8 > 0))
    emask = ((deg == 1) & (skel_u8 > 0))
    out = skel_u8.copy()
    blobs = []
    n_small = 0
    min_area = config.MIN_SKEL_COMP_PX * scale
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        sel = labels == i
        jpx = int((sel & jmask).sum())
        ep = int((sel & emask).sum())
        fill = area / max(w * h, 1)
        jdens = jpx / max(area, 1)
        reason = None
        if area < min_area:
            reason = "small_component"
            n_small += 1
        elif jdens > config.BLOB_JDENSITY_MAX and area < 6000 * scale:
            reason = "high_junction_density"
        elif fill > config.BLOB_FILL_MAX and (jpx > config.BLOB_JPX_MIN * scale
                                               or ep > config.BLOB_EP_MIN) \
                and not (jpx <= 2 and ep <= 2):
            reason = "compact_blob"
        if reason:
            out[sel] = 0
            blobs.append({"bbox_px": [x, y, w, h], "skeleton_px": area,
                          "junction_px": jpx, "endpoints": ep,
                          "fill": round(fill, 4), "reason": reason})
    return out, blobs, n_small


def extract_arcs(skel_u8, deg, jclusters, endpoints, scale=1.0):
    """去分支像素后的连通域=弧段（同首跑逻辑，端点查表提速）。"""
    jmask = ((deg >= 3) & (skel_u8 > 0)).astype(np.uint8)
    skel_no_j = ((skel_u8 > 0) & (jmask == 0)).astype(np.uint8)
    n_arc, arc_labels = cv2.connectedComponents(skel_no_j, connectivity=8)
    jid = {}
    for ci, (_, _, members) in enumerate(jclusters):
        for m in members:
            jid[m] = ci
    ep_id = {p: i for i, p in enumerate(endpoints)}
    arcs = []
    n_dropped = 0
    min_arc = max(3, int(round(config.MIN_ARC_PX * scale)))
    for aid in range(1, n_arc):
        ys, xs = np.nonzero(arc_labels == aid)
        if len(ys) < min_arc:
            n_dropped += 1
            continue
        pixels = list(zip(ys.tolist(), xs.tolist()))
        keys = []
        for (y, x) in pixels:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in jid:
                        k = ("J", jid[q])
                        if k not in keys:
                            keys.append(k)
        for p in pixels:
            if deg[p[0], p[1]] == 1 and p in ep_id:
                k = ("E", ep_id[p])
                if k not in keys:
                    keys.append(k)
        arcs.append({"pixels": pixels, "keys": keys, "n_px": len(pixels)})
    spur_lim = (config.SPUR_PRUNE_PX + config.MIN_ARC_PX) * scale
    for a in arcs:
        a["spur"] = (a["n_px"] < spur_lim
                     and len([k for k in a["keys"] if k[0] == "J"]) == 1
                     and len(a["keys"]) <= 2)
    return arcs, n_dropped


class _UF:
    """并查集（短弧收缩用）。"""

    def __init__(self, items):
        self.p = {i: i for i in items}

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def contract_short_arcs(jclusters, endpoints, arcs, scale=1.0):
    """短弧收缩：两分支簇间弧长<=SHORT_ARC_CONTRACT_PX并为一个逻辑节点。

    返回 (logical_nodes, arcs2, stats)。logical_nodes:
    [{key,kind:'J'/'E',y,x,n_junction_px,diameter_px,member_clusters}]
    arcs2: 键已重映射、自环弧已剔除的弧（pixels/keys/n_px/spur）。
    """
    uf = _UF(range(len(jclusters)))
    lim = config.SHORT_ARC_CONTRACT_PX * scale
    n_contract = 0
    for a in arcs:
        js = [k[1] for k in a["keys"] if k[0] == "J"]
        if len(js) == 2 and a["n_px"] <= lim and not a["spur"]:
            uf.union(js[0], js[1])
            n_contract += 1
    # 近距离分叉判一个复杂分支区：簇中心距<=CLUSTER_CONTRACT_DIST_PX并簇
    # （N圈上下入口分叉、符号内密分叉靠此合并；实测56/72/88px结果相同，取56防误并）
    dlim = config.CLUSTER_CONTRACT_DIST_PX * scale
    n_dist = 0
    for i in range(len(jclusters)):
        for j in range(i + 1, len(jclusters)):
            dy = jclusters[i][0] - jclusters[j][0]
            dx = jclusters[i][1] - jclusters[j][1]
            if dy * dy + dx * dx <= dlim * dlim:
                uf.union(i, j)
                n_dist += 1
    groups = {}
    for ci in range(len(jclusters)):
        groups.setdefault(uf.find(ci), []).append(ci)
    logical = []
    remap = {}
    for root, members in sorted(groups.items()):
        ys, xs, nj = [], [], 0
        for ci in members:
            cy, cx, mem = jclusters[ci]
            ys += [m[0] for m in mem]
            xs += [m[1] for m in mem]
            nj += len(mem)
        key = ("L", len(logical))
        for ci in members:
            remap[("J", ci)] = key
        diam = float(np.hypot(max(xs) - min(xs), max(ys) - min(ys))) if xs else 0.0
        logical.append({"key": key, "kind": "J",
                        "y": float(np.mean(ys)), "x": float(np.mean(xs)),
                        "n_junction_px": nj, "diameter_px": round(diam, 1),
                        "member_clusters": members})
    for ei, (ey, ex) in enumerate(endpoints):
        key = ("E", ei)
        logical.append({"key": key, "kind": "E", "y": float(ey), "x": float(ex),
                        "n_junction_px": 0, "diameter_px": 0.0, "member_clusters": []})
    arcs2, n_selfloop, n_isoloop = [], 0, 0
    for a in arcs:
        keys = []
        for k in a["keys"]:
            nk = remap.get(k, k)
            if nk not in keys:
                keys.append(nk)
        if len(keys) == 1 and keys[0][0] == "L":
            n_selfloop += 1  # 环内弧（N圈/⊙环），收缩后成自环剔除
            continue
        if len(keys) == 0:
            n_isoloop += 1  # 孤立闭环（C1圈/符号环），无端点不建段
            continue
        arcs2.append({"pixels": a["pixels"], "keys": keys,
                      "n_px": a["n_px"], "spur": a["spur"]})
    stats = {"contracted_short_arcs": n_contract, "distance_merged_pairs": n_dist,
             "selfloop_arcs_dropped": n_selfloop, "isolated_loop_arcs_dropped": n_isoloop,
             "logical_junction_nodes": len(groups)}
    return logical, arcs2, stats


def trace2(gray, mask=None, ocr_items=None, fixed_threshold=None, scale=1.0):
    """第二轮主追踪。返回 dict（skeleton/foreground/erase_mask/logical_nodes/
    arcs/text_breaks/blob_zones/stats）。ocr_items为空时不擦文字（兼容首跑）。"""
    fg = trace_tile.binarize(gray, mask=mask, fixed_threshold=fixed_threshold)
    erase_mask = np.zeros(gray.shape, dtype=np.uint8)
    if ocr_items:
        fg, erase_mask = erase_text(fg, ocr_items, scale=scale)
    fg, n_removed = trace_tile.remove_small(
        fg, max(3, int(round(config.MIN_COMPONENT_PX * scale))))
    skel = skeletonize(fg > 0)
    skel_u8 = skel.astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel_u8)
    skel_u8, blobs, n_small_comp = filter_blob_components(skel_u8, deg, scale=scale)
    deg = trace_tile.neighbor_degree(skel_u8)
    jmask = ((deg >= 3) & (skel_u8 > 0)).astype(np.uint8)
    emask = ((deg == 1) & (skel_u8 > 0)).astype(np.uint8)
    jy, jx = np.nonzero(jmask)
    jclusters = trace_tile.cluster_points(
        list(zip(jy.tolist(), jx.tolist())),
        max(2, int(round(config.JUNCTION_CLUSTER_PX * scale))))
    ey, ex = np.nonzero(emask)
    endpoints = list(zip(ey.tolist(), ex.tolist()))
    arcs, n_dropped = extract_arcs(skel_u8, deg, jclusters, endpoints, scale=scale)
    logical, arcs2, cstats = contract_short_arcs(jclusters, endpoints, arcs, scale=scale)
    # 文字擦除断口：端点距擦除区近 -> 待确认，不桥接
    text_breaks = []
    if ocr_items:
        dist = cv2.distanceTransform((erase_mask == 0).astype(np.uint8), cv2.DIST_L2, 5)
        near = config.TEXT_BREAK_NEAR_PX * scale
        for (y, x) in endpoints:
            if dist[y, x] <= near:
                text_breaks.append({"kind": "text_erase_break", "px": [int(x), int(y)],
                                    "dist_to_erase_px": round(float(dist[y, x]), 1),
                                    "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"})
    stats = {
        "removed_small_components": int(n_removed),
        "skeleton_px": int((skel_u8 > 0).sum()),
        "junction_clusters_raw": len(jclusters),
        "endpoints": len(endpoints),
        "arcs_raw": len(arcs),
        "arcs_dropped_short": int(n_dropped),
        "spur_arcs": int(sum(1 for a in arcs if a["spur"])),
        "blob_components_dropped": len(blobs),
        "small_skeleton_components_dropped": int(n_small_comp),
        "text_erase_breaks": len(text_breaks),
    }
    stats.update(cstats)
    stats["arcs_after_contract"] = len(arcs2)
    return {"skeleton": skel_u8, "foreground": fg, "erase_mask": erase_mask,
            "degree": deg, "logical_nodes": logical, "arcs": arcs2,
            "text_breaks": text_breaks, "blob_zones": blobs, "stats": stats}
