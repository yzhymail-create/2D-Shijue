# -*- coding: utf-8 -*-
"""骨架追踪：只吃PNG像素+遮罩（需求R13/R22）。

二值化 -> 去小连通域 -> Zhang-Suen细化 -> 度数找分支/端点 ->
分支像素聚类 -> 弧段拼段（保留像素链）-> 毛刺剪除。
不许import ezdxf。bool一律转uint8后给OpenCV（Windows约束）。
"""
import cv2
import numpy as np
from skimage.morphology import skeletonize

import config


def binarize(gray, mask=None, fixed_threshold=None):
    """二值化。fixed_threshold=None用Otsu，否则用固定阈值（稳定性对比）。
    返回 foreground uint8（255=前景线）。遮罩区清零。"""
    if fixed_threshold is None:
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    else:
        _, bw = cv2.threshold(gray, fixed_threshold, 255, cv2.THRESH_BINARY)
    fg = (bw < 128).astype(np.uint8) * 255
    if fg.mean() > 127:  # 前景占比>50%说明反了
        fg = 255 - fg
    if mask is not None:
        fg[mask > 0] = 0
    return fg


def remove_small(fg, min_px):
    """剔除小连通域（文字碎片/噪点）。返回 (清理后fg, 剔除数)。"""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    out = fg.copy()
    removed = 0
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_px:
            out[labels == i] = 0
            removed += 1
    return out, removed


def neighbor_degree(skel_u8):
    """骨架每像素8邻域度数。输入uint8（255=骨架），输出度数图。"""
    k = np.ones((3, 3), dtype=np.uint8)
    k[1, 1] = 0
    s01 = (skel_u8 > 0).astype(np.uint8)
    cnt = cv2.filter2D(s01, -1, k, borderType=cv2.BORDER_CONSTANT)
    return cnt * s01


def cluster_points(pts_yx, radius):
    """把相邻点聚类（贪心：距离<=radius归一簇）。返回簇中心列表[(y,x)]。"""
    clusters = []
    used = [False] * len(pts_yx)
    pts = [tuple(p) for p in pts_yx]
    for i, p in enumerate(pts):
        if used[i]:
            continue
        stack, members = [i], []
        used[i] = True
        while stack:
            j = stack.pop()
            members.append(pts[j])
            for k2, q in enumerate(pts):
                if not used[k2] and abs(q[0] - pts[j][0]) <= radius and abs(q[1] - pts[j][1]) <= radius:
                    used[k2] = True
                    stack.append(k2)
        ys = [m[0] for m in members]
        xs = [m[1] for m in members]
        clusters.append((float(np.mean(ys)), float(np.mean(xs)), members))
    return clusters


def trace(gray, mask=None, fixed_threshold=None):
    """主追踪。返回 dict：
    skeleton(uint8), junction_clusters[(y,x,members)], endpoints[(y,x)],
    arcs[{pixels:[(y,x)...], ends:(node_key_a,node_key_b)}], stats
    节点键：('J',簇号) 分支簇；('E',端点号) 端点。"""
    fg = binarize(gray, mask=mask, fixed_threshold=fixed_threshold)
    fg, n_removed = remove_small(fg, config.MIN_COMPONENT_PX)
    skel = skeletonize(fg > 0)
    skel_u8 = skel.astype(np.uint8) * 255
    deg = neighbor_degree(skel_u8)
    jmask = ((deg >= 3) & (skel_u8 > 0)).astype(np.uint8)
    emask = ((deg == 1) & (skel_u8 > 0)).astype(np.uint8)
    jy, jx = np.nonzero(jmask)
    jclusters = cluster_points(list(zip(jy.tolist(), jx.tolist())), config.JUNCTION_CLUSTER_PX)
    ey, ex = np.nonzero(emask)
    endpoints = list(zip(ey.tolist(), ex.tolist()))
    # 去掉分支像素后的连通域=弧段
    skel_no_j = ((skel_u8 > 0) & (jmask == 0)).astype(np.uint8)
    n_arc, arc_labels = cv2.connectedComponents(skel_no_j, connectivity=8)
    # 分支簇编号图：像素->簇号
    jid = {}
    for ci, (_, _, members) in enumerate(jclusters):
        for m in members:
            jid[m] = ci
    H, W = skel_u8.shape
    arcs = []
    n_dropped = 0
    for aid in range(1, n_arc):
        ys, xs = np.nonzero(arc_labels == aid)
        if len(ys) < config.MIN_ARC_PX:
            n_dropped += 1
            continue
        pixels = list(zip(ys.tolist(), xs.tolist()))
        # 两端相邻的节点键：查弧像素邻域内的分支像素/端点
        keys = []
        pset = set(pixels)
        for (y, x) in pixels:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in jid:
                        k = ("J", jid[q])
                        if k not in keys:
                            keys.append(k)
        eps = [p for p in pixels if deg[p[0], p[1]] == 1]
        for p in eps:
            k = ("E", endpoints.index(p))
            if k not in keys:
                keys.append(k)
        arcs.append({"pixels": pixels, "keys": keys, "n_px": len(pixels)})
    # 毛刺剪除：只有一端连分支、另一端为端点且像素数<SPUR_PRUNE的弧标记为毛刺
    for a in arcs:
        a["spur"] = (len(a["pixels"]) < config.SPUR_PRUNE_PX + config.MIN_ARC_PX
                     and len([k for k in a["keys"] if k[0] == "J"]) == 1)
    stats = {
        "removed_small_components": int(n_removed),
        "skeleton_px": int((skel_u8 > 0).sum()),
        "junction_clusters": len(jclusters),
        "endpoints": len(endpoints),
        "arcs_kept": len(arcs),
        "arcs_dropped_short": int(n_dropped),
        "spur_arcs": int(sum(1 for a in arcs if a["spur"])),
    }
    return {"skeleton": skel_u8, "foreground": fg, "degree": deg,
            "junction_clusters": jclusters, "endpoints": endpoints,
            "arcs": arcs, "stats": stats}
