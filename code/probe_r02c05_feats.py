# -*- coding: utf-8 -*-
"""探针2：漏描连通域特征 + 骨架最长弧占比 + 误描圆定位。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from skimage.morphology import skeletonize

import config
import objects as objects_mod
import skel_utils
import trace_tile
import zone

man = json.loads((config.QA_DIR / "tiles" / "manifest.json").read_text(encoding="utf-8"))
spec = next(t for t in man["tiles"] if t["tile_id"] == "T_r02_c05")
bbox = tuple(spec["bbox_drawing"])
ppu = config.PX_PER_UNIT
gg = cv2.imread(spec["images"]["geom"], cv2.IMREAD_GRAYSCALE)
lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
rects, _ = zone.tables_from_layout(lay, bbox, ppu, gg.shape)
table_mask = zone.make_mask(gg.shape, rects)
fg = trace_tile.binarize(gg, mask=table_mask)
fg, _ = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
labels, feats = objects_mod._component_features(fg, 1.0)

print("config: PATH_FILL_MAX=%s ARC_JPX_MAX=%s ARC_EP_MAX=%s LINE_MAXDIST_MAX=%s "
      "CONN_MIN_AREA=%s MIN_AREA=%s MARK_RING_MAX_BBOX=%s" % (
          config.OBJ_PATH_FILL_MAX, config.OBJ_ARC_JPX_MAX, config.OBJ_ARC_EP_MAX,
          config.OBJ_LINE_MAXDIST_MAX, config.OBJ_CONN_MIN_AREA_PX,
          config.OBJ_MIN_AREA_PX, config.MARK_RING_MAX_BBOX_PX))

skel = skeletonize(fg > 0).astype(np.uint8) * 255
deg = trace_tile.neighbor_degree(skel)

for cid in (27, 99, 84, 104):
    f = feats[cid]
    cat, why = objects_mod._classify(f, 1.0)
    # 该连通域骨架弧表
    sub = ((labels == cid) & (skel > 0)).astype(np.uint8) * 255
    dsub = trace_tile.neighbor_degree(sub)
    _am, arcs = skel_utils.build_arc_table(sub, dsub)
    lens = sorted((a["length"] for a in arcs.values()), reverse=True)
    print("\ncomp=%d bbox=%s area=%d fill=%.4f jpx=%d ep=%d maxdist=%.2f skel_px=%d" % (
        cid, f["bbox_px"], f["area_px"], f["fill"], f["skeleton_junction_px"],
        f["skeleton_endpoints"], f["maxdist"], f["skeleton_px"]))
    print("  判类:", cat, "|", why)
    print("  弧数=%d 最长弧=%s 前5=%s bbox宽=%d 最长弧/宽=%.2f" % (
        len(lens), lens[0] if lens else 0, lens[:5], f["bbox_px"][2],
        (lens[0] / f["bbox_px"][2]) if lens else 0))

# 误描圆：通道图里双圆连接器视图左圆被描红。视图大约在 x700-900,y850-1000
# 找覆盖该区域的连通域
print("\n--- 误描圆区域连通域（x 650~950, y 800~1050）---")
for f in feats[1:]:
    x, y, w, h = f["bbox_px"]
    if x < 950 and x + w > 650 and y < 1050 and y + h > 800:
        cat, why = objects_mod._classify(f, 1.0)
        print("comp=%d bbox=%s area=%d fill=%.4f jpx=%d ep=%d maxdist=%.2f -> %s | %s" % (
            f["comp_id"], f["bbox_px"], f["area_px"], f["fill"],
            f["skeleton_junction_px"], f["skeleton_endpoints"], f["maxdist"], cat, why))
