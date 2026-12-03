# -*- coding: utf-8 -*-
"""探针3：四块连通域弧长统计，验证"主导弧救援"判据不误救表格/视图。"""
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

SPECS = {
    "tileA": ((26400.0, 550.0, 26800.0, 850.0), "work_tileA/tileA_geom_8px.png"),
    "val": ((26800.0, 550.0, 27200.0, 850.0), "work_val/val_geom_8px.png"),
}
man = json.loads((config.QA_DIR / "tiles" / "manifest.json").read_text(encoding="utf-8"))
for t in man["tiles"]:
    if t["tile_id"] in ("T_r04_c01", "T_r02_c05"):
        SPECS[t["tile_id"]] = (tuple(t["bbox_drawing"]), t["images"]["geom"])

lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
for name, (bbox, geom) in SPECS.items():
    gg = cv2.imread(str(config.QA_DIR / geom) if not geom.startswith("/") else geom,
                    cv2.IMREAD_GRAYSCALE)
    rects, _ = zone.tables_from_layout(lay, bbox, config.PX_PER_UNIT, gg.shape)
    table_mask = zone.make_mask(gg.shape, rects)
    fg = trace_tile.binarize(gg, mask=table_mask)
    fg, _ = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
    labels, feats = objects_mod._component_features(fg, 1.0)
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    print("\n==== %s ====" % name)
    for f in feats[1:]:
        cat, _why = objects_mod._classify(f, 1.0)
        if cat == objects_mod.CAT_PATH:
            continue
        sub = ((labels == f["comp_id"]) & (skel > 0)).astype(np.uint8) * 255
        if not sub.any():
            continue
        dsub = trace_tile.neighbor_degree(sub)
        _am, arcs = skel_utils.build_arc_table(sub, dsub)
        lens = sorted((a["length"] for a in arcs.values()), reverse=True)
        top1 = lens[0] if lens else 0
        top2 = sum(lens[:2])
        mx = max(f["bbox_px"][2], f["bbox_px"][3])
        flag = " <== 会被救援?" if (top1 >= 250 and top2 >= 0.6 * mx) else ""
        print("comp=%d %s bbox=%s area=%d fill=%.3f jpx=%d ep=%d top1=%d top2sum=%d maxwh=%d ratio=%.2f%s" % (
            f["comp_id"], cat, f["bbox_px"], f["area_px"], f["fill"],
            f["skeleton_junction_px"], f["skeleton_endpoints"], top1, top2, mx,
            top2 / max(mx, 1), flag))
