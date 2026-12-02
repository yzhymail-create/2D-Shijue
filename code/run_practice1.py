# -*- coding: utf-8 -*-
"""单图练习1入口（2026-12-02 用户定：上一张截图重新识别，先在
一张图上练新方法，简单快速出结果）。

对象：tileA 一块（与第一里程碑实验同一块、同一渲染像素）。
按《对象定义与方法重整_20261202.md》新链只练第3/4/5步：
- 第3步 视图成区：objects.detect_objects 原有隔离（连接器视图/
  表格）之外，新加卡扣详图成区（objects.detect_clip_detail_zones，
  局部骨架分支+端点密度），区内挖掉、登记穿线进出点、画通道接续；
- 第4步 标记登记：锚点（N/TERM/IPS，objects走廊上检出，只登记）
  + 孤立连通域分类（objects.classify_isolated_components）；
  只擦不触线标记（圆圈/箭头/引线/独立详图），压线标记不擦（R41）；
- 第5步 路径骨架：只在剩下的路径类像素上细化，与里程碑实验
  同口径计数（端点deg==1、分支像素deg>=3），叠加图亲眼验。

不跑OCR/命名/长度/拓扑（语义门控未开，只报观察+计数）。
参数全在config.py。真值不许改，本入口不读真值。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_practice1.py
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

BBOX = config.BBOX  # tileA（与config同值，审查G-4去重：只在config定义）
ZOOM_DRAWING = (26480, 700, 26620, 800)  # N6放大区（与里程碑实验同）
# 里程碑实验同口径基线（milestone1_20261202_132250.json s4a_geometry）
BASELINE = {"endpoints_deg1": 47, "junction_px_deg3": 1246,
            "skeleton_px": 21524, "foreground_px": 27239}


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
           "scope": "单图练习1：新链第3步卡扣成区+第4步标记登记擦除+第5步骨架，无OCR/命名/长度/拓扑",
           "baseline_milestone1": BASELINE}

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

    # ---- 第3步新增：卡扣详图成区 ----
    zones, zone_mask, fg, skel0 = objects_mod.detect_clip_detail_zones(
        gg, corridor_mask, scale=1.0)
    _, base_counts = skel_counts(fg)
    out["s3_clip_zones"] = zones
    out["counts_before"] = base_counts

    # ---- 第4步：孤立连通域标记分类 ----
    iso, main_id, lab = objects_mod.classify_isolated_components(fg, skel0, scale=1.0)
    out["s4_isolated"] = iso
    erase_mask = np.zeros(gg.shape, dtype=np.uint8)
    for c in iso:
        if c["erase"]:
            erase_mask[lab == c["comp_id"]] = 255

    # ---- 第5步：挖区+擦标记后只对路径类抽骨架，通道接续 ----
    practice_mask = cv2.bitwise_or(cv2.bitwise_or(corridor_mask, zone_mask),
                                   erase_mask)
    fg2 = trace_tile.binarize(gg, mask=practice_mask)
    fg2, n_removed2 = trace_tile.remove_small(fg2, config.MIN_COMPONENT_PX)
    # 穿线点：挖区后骨架的端点中，距区掩膜近且所在弧为长弧者
    # （详图笔画在区外的短桩弧长短，不接；区内原始穿界点只登记）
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
        # 区掩膜连通域与 zones 顺序不保证一致，按 bbox 中心找对应域
        bx, by, bw, bh = z["bbox_px"]
        zid = int(zone_lab[by + bh // 2, bx + bw // 2]) if zone_lab is not None else 0
        pts = []
        for (y, x) in cut_eps:
            # 端点须贴着本区：取其3x3邻域内最近的区像素所属域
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

    # ---- 叠加图（与里程碑实验同画法：原图灰+骨架红）----
    vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    vis[skel2 > 0] = (0, 0, 255)
    full_png = config.QA_DIR / ("tileA_practice1_geometry_overlay_%s.png" % ts)
    zoom_png = config.QA_DIR / ("tileA_practice1_geometry_overlay_zoom_N6_%s.png" % ts)
    cv2.imwrite(str(full_png), vis)
    cv2.imwrite(str(zoom_png), vis[cy1:cy2, cx1:cx2])
    out["overlay"] = full_png.name
    out["overlay_zoom"] = zoom_png.name

    out_path = config.WORK_DIR / ("practice1_%s.json" % ts)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8")
    erased = [c for c in iso if c["erase"]]
    print("== tileA 单图练习1（新链3/4/5步）ts=%s ==" % ts)
    print("卡扣详图区:", len(zones),
          [(z["zone_id"], z["junction_px"], len(z["entry_exit_px"])) for z in zones])
    print("孤立域:", len(iso), "擦除:", len(erased),
          {c: sum(1 for e in erased if e["category"] == c)
           for c in sorted({e["category"] for e in erased})})
    print("擦前:", base_counts)
    print("擦后:", counts2)
    print("对基线差:", out["delta_vs_baseline"])
    print("叠加图:", full_png.name, zoom_png.name)
    print("产物:", out_path)


if __name__ == "__main__":
    main()
