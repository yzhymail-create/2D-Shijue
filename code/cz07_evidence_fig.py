# -*- coding: utf-8 -*-
"""CZ07 五份观测统一整图坐标对照图（GPT 候选组传递性复审 P1-4）。

五列（tileA/T2_r02_c02/T2_r02_c03/T2_r03_c02/T2_r03_c03），
每列：原始 tile 裁图（full 渲染）+ 最终骨架裁图，同一整图
坐标窗口（以 CZ07 区中心为中心），叠加区 bbox（红框）、区
中心（红十字）、入口/出口路径桩（蓝点）、切断端点（绿点）；
列首标 tile/zone/run_id/结构化状态，图底附邻接小表与候选组
关系（读 compare v3 JSON）。窗口超出该 tile 的部分填灰并
注明「块外」——tileA 的 CZ07 正是被块边裁断的残片。
图题明确标注：观测对照，不代表跨块身份已确认。
输出 qa/tiles_offset/cz07_5obs_evidence.png。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import config
from compare_offset_pilot import latest_json, zone_status_structured

PPU = config.PX_PER_UNIT
HALF_UNITS = 36.0          # 窗口半宽（图纸单位）
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
SPECS = [("tileA", "work_tileA", "CZ07",
          "qa/work_tileA/tileA_full_8px.png"),
         ("T2_r02_c02", "work_T2_r02_c02", "CZ07",
          "qa/tiles_offset/T2_r02_c02/T2_r02_c02_full_8px.png"),
         ("T2_r02_c03", "work_T2_r02_c03", "CZ09",
          "qa/tiles_offset/T2_r02_c03/T2_r02_c03_full_8px.png"),
         ("T2_r03_c02", "work_T2_r03_c02", "CZ01",
          "qa/tiles_offset/T2_r03_c02/T2_r03_c02_full_8px.png"),
         ("T2_r03_c03", "work_T2_r03_c03", "CZ01",
          "qa/tiles_offset/T2_r03_c03/T2_r03_c03_full_8px.png")]


def crop_window(img, bbox, cx, cy, half):
    """把 tile 像素图按整图坐标窗口裁出；块外填灰(200)。"""
    bx1, by1, bx2, by2 = bbox
    size = int(round(2 * half * PPU))
    out = np.full((size, size), 200, np.uint8)
    wx1, wy2 = cx - half, cy + half      # 窗口左/上（整图坐标）
    px0 = int(round((wx1 - bx1) * PPU))
    py0 = int(round((by2 - wy2) * PPU))
    H, W = img.shape[:2]
    sx0, sy0 = max(px0, 0), max(py0, 0)
    sx1, sy1 = min(px0 + size, W), min(py0 + size, H)
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 - py0:sy1 - py0, sx0 - px0:sx1 - px0] = \
            img[sy0:sy1, sx0:sx1]
    return out, (wx1, wy2)


def to_win(dx, dy, win):
    wx1, wy2 = win
    return (int(round((dx - wx1) * PPU)),
            int(round((wy2 - dy) * PPU)))


def main():
    root = config.QA_DIR.parent
    runs = []
    for tile, work, zid, full_rel in SPECS:
        d, _ = latest_json(work)
        z = next(z for z in d["channels"] if z["zone_id"] == zid)
        bc = d["boundary_continuation"]
        bx1, by1, bx2, by2 = bc["tile_bbox_drawing"]
        x, y, w, h = z["bbox_px"]
        center = (bx1 + (x + w / 2) / PPU, by2 - (y + h / 2) / PPU)
        runs.append({"tile": tile, "work": work, "zid": zid,
                     "d": d, "z": z, "bbox": bc["tile_bbox_drawing"],
                     "center": center, "full": root / full_rel,
                     "skel": config.QA_DIR / work / d["skeleton_final_png"]})
    cx = float(np.mean([r["center"][0] for r in runs]))
    cy = float(np.mean([r["center"][1] for r in runs]))

    size = int(round(2 * HALF_UNITS * PPU))
    head_h, gap, table_h = 150, 10, 500
    W = 5 * size + 6 * gap
    H = head_h + 2 * size + 3 * gap + table_h
    canvas = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(FONT, 30)
    f_head = ImageFont.truetype(FONT, 21)
    f_small = ImageFont.truetype(FONT, 19)
    dr.text((gap, 8), "CZ07 五份观测统一整图坐标对照（观测对照，"
                       "不代表跨块身份已确认）", fill="black",
            font=f_title)
    dr.text((gap, 48), "窗口中心整图坐标 (%.1f, %.1f)，±%.0f 单位"
                       "（8px/单位）；上=原始渲染裁图，下=最终骨架"
                       "裁图；红框=卡扣区 bbox，红十字=区中心，"
                       "蓝点=入口/出口路径桩，绿点=切断端点，"
                       "灰=该 tile 之外" % (cx, cy, HALF_UNITS),
            fill="black", font=f_small)

    table_rows = []
    for ci, r in enumerate(runs):
        x0 = gap + ci * (size + gap)
        d, z, bbox = r["d"], r["z"], r["bbox"]
        bx1, by1, bx2, by2 = bbox
        ss = zone_status_structured(z)
        node = next((n for n in d["clip_eyelet_nodes"]
                     if n.get("zone_id") == r["zid"]), None)
        dr.text((x0, 82), "%s / %s" % (r["tile"], r["zid"]),
                fill="black", font=f_head)
        dr.text((x0, 108), "run %s" % (d.get("run_id") or "")[-15:],
                fill="black", font=f_small)
        dr.text((x0, 130), "%s stubs=%d" % (
            ss["continuation_state"], ss["stub_count"]),
            fill="black", font=f_small)
        full = cv2.imread(str(r["full"]), cv2.IMREAD_GRAYSCALE)
        skel = cv2.imread(str(r["skel"]), cv2.IMREAD_GRAYSCALE)
        for row, img in enumerate((full, skel)):
            crop, win = crop_window(img, bbox, cx, cy, HALF_UNITS)
            rgb = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB)
            if row == 1:   # 骨架：白线黑底，骨架像素涂红、底转白
                m = crop > 128
                rgb[:] = (255, 255, 255)
                rgb[m] = (220, 0, 0)
                rgb[crop == 200] = (200, 200, 200)   # 块外灰保留
            pim = Image.fromarray(rgb)
            y0 = head_h + gap + row * (size + gap)
            canvas.paste(pim, (x0, y0))
            # 区 bbox + 中心
            zx, zy, zw, zh = z["bbox_px"]
            zx1 = bx1 + zx / PPU; zy2 = by2 - zy / PPU
            zx2 = bx1 + (zx + zw) / PPU; zy1 = by2 - (zy + zh) / PPU
            p1 = to_win(zx1, zy2, win); p2 = to_win(zx2, zy1, win)
            dr.rectangle([x0 + p1[0], y0 + p1[1],
                          x0 + p2[0], y0 + p2[1]],
                         outline=(255, 0, 0), width=3)
            cc = to_win(*r["center"], win)
            dr.line([x0 + cc[0] - 10, y0 + cc[1],
                     x0 + cc[0] + 10, y0 + cc[1]],
                    fill=(255, 0, 0), width=3)
            dr.line([x0 + cc[0], y0 + cc[1] - 10,
                     x0 + cc[0], y0 + cc[1] + 10],
                    fill=(255, 0, 0), width=3)
            for e in z["inventory_entry_exit"]:
                if e.get("class") != "path":
                    continue
                dx = bx1 + e["x"] / PPU; dy = by2 - e["y"] / PPU
                p = to_win(dx, dy, win)
                dr.ellipse([x0 + p[0] - 6, y0 + p[1] - 6,
                            x0 + p[0] + 6, y0 + p[1] + 6],
                           fill=(0, 0, 255))
            for e in z["inventory_cut_endpoints"]:
                if e.get("class") != "path":
                    continue
                p = to_win(e["drawing"][0], e["drawing"][1], win)
                dr.ellipse([x0 + p[0] - 5, y0 + p[1] - 5,
                            x0 + p[0] + 5, y0 + p[1] + 5],
                           outline=(0, 160, 0), width=3)
        table_rows.append(
            "%s/%s：状态 %s，桩 %d（%s），配对 %d，眼圈节点 %s，"
            "区 %dx%dpx，中心 (%.1f, %.1f)" % (
                r["tile"], r["zid"], ss["continuation_state"],
                ss["stub_count"], "、".join(z["path_stubs"]) or "无",
                len(z["pairs_drawn"]),
                ("%s cov=%.3f" % (node["node_id"],
                                  node.get("coverage") or 0))
                if node else "无",
                z["bbox_px"][2], z["bbox_px"][3],
                r["center"][0], r["center"][1]))

    v3 = json.loads((config.QA_DIR / "tiles_offset" /
                     "compare_tileA_vs_offset_v3.json")
                    .read_text(encoding="utf-8"))
    cz = v3["CZ07_evidence"]
    ty = head_h + 2 * size + 3 * gap + 6
    dr.text((gap, ty), "邻接小表（每份观测的局部邻接/证据）：",
            fill="black", font=f_head)
    for i, row in enumerate(table_rows):
        dr.text((gap, ty + 32 + i * 26), row, fill="black",
                font=f_small)
    gy = ty + 32 + 5 * 26 + 10
    dr.text((gap, gy), "候选组关系（compare v3，受约束成组）：",
            fill="black", font=f_head)
    lines = []
    for g in cz["zone_candidate_groups"]:
        lines.append("%s：%s → %s" % (
            g["global_candidate_id"], "、".join(g["members"]),
            g["final_status"]))
    lines.append("组间 conflict_relations %d 条（尺寸/状态/桩数"
                 "约束不全过，逐条见 v3 JSON）；节点组 %s（4 块"
                 "眼圈节点两两相容，probable_match）" % (
                     len(cz["zone_conflict_relations"]),
                     cz["node_candidate_group"]["global_candidate_id"]))
    lines.append("结论：发现更完整观测=成立；局部两桩配对=仅 "
                 "T2_r03_c03 单块内成立；跨块身份=未确认；"
                 "全局接续=未完成。")
    for i, ln in enumerate(lines):
        dr.text((gap, gy + 32 + i * 26), ln, fill="black",
                font=f_small)

    out = config.QA_DIR / "tiles_offset" / "cz07_5obs_evidence.png"
    canvas.save(out)
    print("->", out, canvas.size)


if __name__ == "__main__":
    main()
