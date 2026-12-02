# -*- coding: utf-8 -*-
"""随机块测试入口（2026-12-03 用户定：随机再找一块测新链）。

链与单图练习2（run_practice2.py）完全一致：第2步分区摘除+
第3步对象隔离/卡扣详图成区挖内部+中心小圆节点候选+第4步标记
登记擦不触线笔画+第5步只对路径类抽骨架+通道接续。参数全用
config现行值，不为本块调参（调了就是过拟合）。本块无冻结真值，
只报观察+计数，不报准确率。不跑OCR/命名/长度/拓扑。
选块：manifest 65块中 status=rendered 的53块排序后，
random.seed(20261203) 顺序抽取：第1抽 T_r00_c11、第2抽
T_r00_c05 均为纯表格无路径（亲眼验geom图），按任务规矩换块，
第3抽 T_r01_c01 有主干+分支，采用。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_random_tile.py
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

TILE_ID = "T_r01_c01"
BBOX = (25890.0, 654.0, 26290.0, 954.0)  # manifest T_r01_c01 bbox_drawing
ZOOM_DRAWING = (26050, 720, 26220, 830)  # 主干中部节点放大区（图纸坐标）
SELECTION = {"seed": 20261203, "pool": "manifest中status=rendered的53块排序",
             "draws": ["T_r00_c11（纯表格无路径，换）",
                       "T_r00_c05（纯表格无路径，换）",
                       "T_r01_c01（有主干+分支，采用）"]}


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
    config.WORK_DIR = config.QA_DIR / ("work_" + TILE_ID)
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = BBOX
    zx1, zy1, zx2, zy2 = ZOOM_DRAWING
    cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
    cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)

    # ---- 渲染像素（分块时已渲染的geom无字图，与练习2同口径8px/单位）----
    geom_png = (config.QA_DIR / "tiles" / TILE_ID
                / (TILE_ID + "_geom_8px.png"))
    gg = cv2.imread(str(geom_png), cv2.IMREAD_GRAYSCALE)
    assert gg is not None, "缺 %s，先跑分块渲染" % geom_png
    out = {"tile": TILE_ID, "bbox_drawing": list(BBOX), "ts": ts,
           "selection": SELECTION,
           "scope": "随机块测试：练习2同链（卡扣成区+中心小圆节点候选+标记擦除+骨架），参数不动，无OCR/命名/长度/拓扑，无真值只报观察"}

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
    # 旧链同口径对照 = counts_before（走廊前景骨架：对象隔离后、
    # 卡扣成区挖内部与标记擦除之前，与里程碑实验4A同口径）
    out["delta_vs_oldchain"] = {
        k: counts2[k] - base_counts[k] for k in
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
    full_png = config.QA_DIR / ("%s_random_geometry_overlay_%s.png" % (TILE_ID, ts))
    zoom_png = config.QA_DIR / ("%s_random_geometry_overlay_zoom_%s.png" % (TILE_ID, ts))
    cv2.imwrite(str(full_png), vis)
    cv2.imwrite(str(zoom_png), vis[cy1:cy2, cx1:cx2])
    out["overlay"] = full_png.name
    out["overlay_zoom"] = zoom_png.name

    out_path = config.WORK_DIR / ("random_%s.json" % ts)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8")
    print("== %s 随机块测试（练习2同链）ts=%s ==" % (TILE_ID, ts))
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
    print("旧链同口径(counts_before):", base_counts)
    print("擦后计数:", counts2)
    print("对旧链差:", out["delta_vs_oldchain"])
    print("叠加图:", full_png.name, zoom_png.name)
    print("产物:", out_path)


if __name__ == "__main__":
    main()
