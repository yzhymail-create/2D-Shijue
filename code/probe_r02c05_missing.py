# -*- coding: utf-8 -*-
"""探针：T_r02_c05 两条横线未描根因定位（2026-12-03）。

逐级复现 run_channel_fix 的掩膜链，定位两条横线（过斜纹卡扣到⊙、
过小符号到大连接器旁⊙）在哪一步被排除：
layout 表区遮罩 → objects 走廊遮罩 → 卡扣区掩膜 → 孤立域擦除 →
practice_mask → fg2 → remove_small。
只读探针，不改生产代码。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np

import config
import objects as objects_mod
import trace_tile
import zone

TILE = "T_r02_c05"
man = json.loads((config.QA_DIR / "tiles" / "manifest.json").read_text(encoding="utf-8"))
spec = next(t for t in man["tiles"] if t["tile_id"] == TILE)
bbox = tuple(spec["bbox_drawing"])
ppu = config.PX_PER_UNIT
gg = cv2.imread(spec["images"]["geom"], cv2.IMREAD_GRAYSCALE)
print("geom shape", gg.shape, "bbox", bbox)

lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
rects, _ = zone.tables_from_layout(lay, bbox, ppu, gg.shape)
table_mask = zone.make_mask(gg.shape, rects)

# 先只用表区遮罩二值化，找长横线连通域
fg_t = trace_tile.binarize(gg, mask=table_mask)
fg_t, _ = trace_tile.remove_small(fg_t, config.MIN_COMPONENT_PX)
n, lab, stats, _ = cv2.connectedComponentsWithStats((fg_t > 0).astype(np.uint8), connectivity=8)
print("表区前景连通域数:", n - 1)
comps = []
for i in range(1, n):
    x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                  int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
    comps.append((i, x, y, w, h, int(stats[i, cv2.CC_STAT_AREA])))
# 长横线候选：w>400 且 h<200
for c in comps:
    if c[3] > 400:
        print("长宽连通域 comp=%d x=%d y=%d w=%d h=%d area=%d" % c)

obj_list, corridor_mask, anchor_list, obj_stats = objects_mod.detect_objects(
    gg, table_mask, lay, bbox, ppu, scale=1.0)
print("obj_stats corridor_mask_px:", obj_stats["corridor_mask_px"],
      "table:", obj_stats["table_mask_px"], "obj_dil:", obj_stats["object_mask_dilated_px"],
      "nonform:", obj_stats["nonformboard_mask_px"])
zones, zone_mask, fg, skel0 = objects_mod.detect_clip_detail_zones(gg, corridor_mask, scale=1.0)
iso, main_id, lab2 = objects_mod.classify_isolated_components(fg, skel0, scale=1.0)
erase_mask = np.zeros(gg.shape, dtype=np.uint8)
for c in iso:
    if c["erase"]:
        erase_mask[lab2 == c["comp_id"]] = 255
practice_mask = cv2.bitwise_or(cv2.bitwise_or(corridor_mask, zone_mask), erase_mask)

# 对每个长宽连通域，逐级查像素被遮比例
for c in comps:
    if c[3] <= 400:
        continue
    sel = lab == c[0]
    tot = int(sel.sum())
    print("\ncomp=%d x=%d y=%d w=%d h=%d area=%d" % c)
    for name, m in [("table_mask", table_mask), ("corridor_mask", corridor_mask),
                    ("zone_mask", zone_mask), ("erase_mask", erase_mask),
                    ("practice_mask", practice_mask)]:
        hit = int((sel & (m > 0)).sum())
        print("  %s 遮掉 %d/%d (%.1f%%)" % (name, hit, tot, 100.0 * hit / tot))

# 对象分类里这些连通域判成什么（detect_objects 内部用同一 fg 口径）
print("\n对象清单（masked 的）：")
for o in obj_list:
    if o["masked"] and o["bbox_px"][2] > 200:
        print("  %s %s bbox=%s area=%d %s" % (o["object_id"], o["category"],
              o["bbox_px"], o["area_px"], o["evidence"][:60]))

# 出证据图：两条线区域在各掩膜下的状态
vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
vis[table_mask > 0] = (255, 200, 0)
vis[(corridor_mask > 0) & (table_mask == 0)] = (0, 140, 255)
vis[(zone_mask > 0)] = (255, 0, 255)
vis[(erase_mask > 0)] = (0, 0, 200)
cv2.imwrite("/tmp/r02c05_masks.png", vis)
print("\n证据图 /tmp/r02c05_masks.png （蓝=表区 橙=走廊对象遮罩 品红=卡扣区 红=擦除）")
