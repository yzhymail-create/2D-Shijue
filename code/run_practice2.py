# -*- coding: utf-8 -*-
"""单图练习2入口（2026-12-02 用户定：有定位的卡扣，中心小圆就是
节点，要提取出来，不许挖区跳过；边界线全挖不描）。

在练习1（新链第3/4/5步：卡扣成区挖内部+标记登记擦除+骨架）之上
补一步：第3步成区后、第5步骨架前，在每个卡扣详图区内检中心小圆
（眼圈，objects.detect_clip_eyelet_nodes，环核相关），产出节点候选
（位置/来源区/覆盖率，状态=候选，Q9未定只进候选不进正式拓扑）。
卡扣区其余笔画照旧挖掉不进骨架；通道接续与计数口径与练习1完全
一致（端点22/分支235应逐个复现），节点候选与最终骨架的位置关系
（离线距离）如实记录。叠加图上节点候选标蓝色（骨架红色）。

不跑OCR/命名/长度/拓扑（语义门控未开，只报观察+计数）。
参数全在config.py。真值不许改，本入口不读真值。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_practice2.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from skimage.morphology import skeletonize

import config
import objects as objects_mod
import trace_tile
import zone

BBOX = config.BBOX  # tileA（与config同值，只在config定义）
ZOOM_DRAWING = (26480, 700, 26620, 800)  # N6放大区（与里程碑实验同）
# 里程碑实验同口径基线（milestone1_20261202_132250.json s4a_geometry）
BASELINE = {"endpoints_deg1": 47, "junction_px_deg3": 1246,
            "skeleton_px": 21524, "foreground_px": 27239}
# 练习1同口径结果（practice1_20261202_135527.json counts_after）
PRACTICE1 = {"endpoints_deg1": 22, "junction_px_deg3": 235,
             "skeleton_px": 13085, "foreground_px": 17502}


def skel_counts(fg):
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    return skel, {
        "foreground_px": int((fg > 0).sum()),
        "skeleton_px": int((skel > 0).sum()),
        "junction_px_deg3": int(((deg >= 3) & (skel > 0)).sum()),
        "endpoints_deg1": int(((deg == 1) & (skel > 0)).sum()),
    }


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.BBOX = BBOX
    config.WORK_DIR = config.QA_DIR / "work_tileA"
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = BBOX
    zx1, zy1, zx2, zy2 = ZOOM_DRAWING
    cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
    cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)

    # ---- 渲染像素（复用里程碑实验同次渲染产物，保证同口径）----
    geom_png = config.WORK_DIR / "tileA_geom_8px.png"
    gg = cv2.imread(str(geom_png), cv2.IMREAD_GRAYSCALE)
    assert gg is not None, "缺 tileA_geom_8px.png，先跑渲染"
    out = {"tile": "tileA", "ts": ts,
           "scope": "单图练习2：练习1全链（卡扣成区+标记擦除+骨架）+卡扣中心小圆节点候选，无OCR/命名/长度/拓扑",
           "baseline_milestone1": BASELINE, "practice1": PRACTICE1}

    # ---- 第2步 分区摘除（表格）+ 第3步原有对象隔离 ----
    lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
    rects, _ = zone.tables_from_layout(lay, BBOX, ppu, gg.shape)
    table_mask = zone.make_mask(gg.shape, rects)
    obj_list, corridor_mask, anchor_list, obj_stats = objects_mod.detect_objects(
        gg, table_mask, lay, BBOX, ppu, scale=1.0)
    out["s2_s3_objects"] = {"objects": len(obj_list),
                            "objects_by_category": obj_stats["objects_by_category"]}
    out["marks_anchors"] = {"stats": obj_stats["anchor_stats_on_corridor"],
                            "note": "N/TERM/IPS只登记不擦（压线标记，R41）"}

    # ---- 第3步新增：卡扣详图成区（与练习1同）----
    zones, zone_mask, fg, skel0 = objects_mod.detect_clip_detail_zones(
        gg, corridor_mask, scale=1.0)
    _, base_counts = skel_counts(fg)
    out["s3_clip_zones"] = zones
    out["counts_before"] = base_counts

    # ---- 练习2新增：卡扣中心小圆（眼圈）节点候选 ----
    clip_nodes, best_by_zone = objects_mod.detect_clip_eyelet_nodes(
        fg, zones, BBOX, ppu, scale=1.0)
    zones_with_node = {nd["zone_id"] for nd in clip_nodes}
    out["clip_eyelet_nodes"] = clip_nodes
    # 无候选区带最高覆盖率回写（审查Y-1：CZ07最高覆盖率要有据可核）
    out["clip_zones_without_node"] = [
        {"zone_id": z["zone_id"],
         "best_coverage": best_by_zone.get(z["zone_id"])}
        for z in zones if z["zone_id"] not in zones_with_node]

    # ---- 第4步：孤立连通域标记分类（与练习1同）----
    iso, main_id, lab = objects_mod.classify_isolated_components(fg, skel0, scale=1.0)
    out["s4_isolated"] = iso
    erase_mask = np.zeros(gg.shape, dtype=np.uint8)
    for c in iso:
        if c["erase"]:
            erase_mask[lab == c["comp_id"]] = 255

    # ---- 第5步：挖区+擦标记后只对路径类抽骨架，通道接续（与练习1同）----
    practice_mask = cv2.bitwise_or(cv2.bitwise_or(corridor_mask, zone_mask),
                                   erase_mask)
    fg2 = trace_tile.binarize(gg, mask=practice_mask)
    fg2, n_removed2 = trace_tile.remove_small(fg2, config.MIN_COMPONENT_PX)
    skel_cut = skeletonize(fg2 > 0).astype(np.uint8) * 255
    deg_cut = trace_tile.neighbor_degree(skel_cut)
    dist_zone = cv2.distanceTransform(
        (zone_mask == 0).astype(np.uint8), cv2.DIST_L2, 5)
    ey, ex = np.nonzero((deg_cut == 1) & (skel_cut > 0))
    cut_eps = [(int(y), int(x)) for y, x in zip(ey.tolist(), ex.tolist())
               if dist_zone[y, x] <= config.CLIP_CHANNEL_NEAR_PX]

    def arc_len_from(ep, cap=config.CLIP_CHANNEL_ARC_CAP_PX):
        """从端点沿骨架走（度数2像素）到分支/另一端点的长度。"""
        seen = {ep}
        frontier = [ep]
        n = 0
        while frontier and n < cap:
            nxt = []
            for (y, x) in frontier:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        q = (y + dy, x + dx)
                        if q in seen or skel_cut[q] == 0:
                            continue
                        seen.add(q)
                        n += 1
                        if deg_cut[q] == 2:
                            nxt.append(q)
            frontier = nxt
        return n

    channels = []
    zone_lab = None
    if zones:
        _nz, zone_lab, _zs, _zc = cv2.connectedComponentsWithStats(
            (zone_mask > 0).astype(np.uint8), connectivity=8)
    for zi, z in enumerate(zones):
        bx, by, bw, bh = z["bbox_px"]
        zid = int(zone_lab[by + bh // 2, bx + bw // 2]) if zone_lab is not None else 0
        pts = []
        for (y, x) in cut_eps:
            sr = config.CLIP_CHANNEL_ZONE_SEARCH_PX
            y0, y1 = max(y - sr, 0), min(y + sr + 1, zone_lab.shape[0])
            x0, x1 = max(x - sr, 0), min(x + sr + 1, zone_lab.shape[1])
            if zid and zid in np.unique(zone_lab[y0:y1, x0:x1]):
                if arc_len_from((y, x)) >= config.CLIP_CHANNEL_MIN_ARC_PX:
                    pts.append([float(x), float(y)])
        drawn = 0
        pool = list(pts)
        while len(pool) >= 2:
            best = None
            for i in range(len(pool)):
                for j in range(i + 1, len(pool)):
                    d = float(np.hypot(pool[i][0] - pool[j][0],
                                       pool[i][1] - pool[j][1]))
                    if best is None or d < best[0]:
                        best = (d, i, j)
            _, i, j = best
            cv2.line(fg2, (int(round(pool[i][0])), int(round(pool[i][1]))),
                     (int(round(pool[j][0])), int(round(pool[j][1]))), 255,
                     config.CLIP_CHANNEL_WIDTH_PX)
            drawn += 1
            pool = [p for k, p in enumerate(pool) if k not in (i, j)]
        channels.append({"zone_id": z["zone_id"],
                         "raw_crossings": len(z["entry_exit_px"]),
                         "channel_points": len(pts), "drawn": drawn,
                         "leftover_points": len(pool)})
    out["s5_channels"] = channels
    skel2, counts2 = skel_counts(fg2)
    counts2["removed_small"] = int(n_removed2)
    out["counts_after"] = counts2
    out["delta_vs_baseline"] = {
        k: counts2[k] - BASELINE[k] for k in
        ("endpoints_deg1", "junction_px_deg3", "skeleton_px", "foreground_px")}
    out["delta_vs_practice1"] = {
        k: counts2[k] - PRACTICE1[k] for k in
        ("endpoints_deg1", "junction_px_deg3", "skeleton_px", "foreground_px")}

    # ---- 节点候选与路径线的位置关系（原骨架+最终骨架两笔账）----
    dist_skel = cv2.distanceTransform(
        (skel2 == 0).astype(np.uint8), cv2.DIST_L2, 5)
    dist_orig = cv2.distanceTransform(
        (skel0 == 0).astype(np.uint8), cv2.DIST_L2, 5)
    for nd in clip_nodes:
        d = float(dist_skel[nd["cy"], nd["cx"]])
        d0 = float(dist_orig[nd["cy"], nd["cx"]])
        nd["dist_to_skeleton_px"] = round(d, 1)
        nd["dist_to_skeleton_units"] = round(d / ppu, 2)
        nd["dist_to_orig_skeleton_px"] = round(d0, 1)
        # 原图上路径线是否穿圆心：单环卡扣线穿圆心（距离~0）；双环
        # 圣诞树卡扣线只到内环为止，圆心距原骨架≈内环半径，如实记。
        # 判据参数在config（CLIP_EYELET_ONLINE_TOL_PX，审查Y-2）；
        # 本入口各调用点scale=1.0，此处同口径带scale
        nd["on_path_line_orig"] = bool(
            d0 <= config.CLIP_EYELET_ONLINE_TOL_PX * 1.0)
        nd["in_zone_mask"] = bool(zone_mask[nd["cy"], nd["cx"]] > 0)

    # ---- 叠加图（骨架红 + 节点候选蓝圈/十字/编号）----
    vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    vis[skel2 > 0] = (0, 0, 255)
    for nd in clip_nodes:
        cv2.circle(vis, (nd["cx"], nd["cy"]), int(nd["r_px"]), (255, 0, 0), 3)
        cv2.drawMarker(vis, (nd["cx"], nd["cy"]), (255, 0, 0),
                       cv2.MARKER_CROSS, 24, 3)
        cv2.putText(vis, "%s %s" % (nd["node_id"], nd["zone_id"]),
                    (nd["cx"] + int(nd["r_px"]) + 6, nd["cy"] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 0), 2)
    full_png = config.QA_DIR / ("tileA_practice2_geometry_overlay_%s.png" % ts)
    zoom_png = config.QA_DIR / ("tileA_practice2_geometry_overlay_zoom_N6_%s.png" % ts)
    cv2.imwrite(str(full_png), vis)
    cv2.imwrite(str(zoom_png), vis[cy1:cy2, cx1:cx2])
    out["overlay"] = full_png.name
    out["overlay_zoom"] = zoom_png.name

    out_path = config.WORK_DIR / ("practice2_%s.json" % ts)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8")
    print("== tileA 单图练习2（练习1全链+卡扣中心小圆节点候选）ts=%s ==" % ts)
    print("卡扣详图区:", len(zones))
    print("卡扣节点候选:", len(clip_nodes))
    for nd in clip_nodes:
        print("  %s 区%s 中心px=(%d,%d) 图纸=(%.1f,%.1f) r=%dpx 覆盖率=%.2f "
              "触碰=%d 离原骨架=%.1fpx 线穿圆心=%s 离最终骨架=%.1fpx 区掩膜内=%s" % (
                  nd["node_id"], nd["zone_id"], nd["cx"], nd["cy"],
                  nd["x"], nd["y"], nd["r_px"], nd["coverage"],
                  nd["touch_components"], nd["dist_to_orig_skeleton_px"],
                  nd["on_path_line_orig"], nd["dist_to_skeleton_px"],
                  nd["in_zone_mask"]))
    print("无节点候选的区:", out["clip_zones_without_node"])
    print("擦后计数:", counts2)
    print("对练习1差:", out["delta_vs_practice1"])
    print("叠加图:", full_png.name, zoom_png.name)
    print("产物:", out_path)


if __name__ == "__main__":
    main()
