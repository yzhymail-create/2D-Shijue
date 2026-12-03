# -*- coding: utf-8 -*-
"""探针4：五块连通域分类快照（改前/改后对比用）。用法: probe_class_snapshot.py <out.json>"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2

import config
import objects as objects_mod
import trace_tile
import zone

SPECS = {
    "tileA": ((26400.0, 550.0, 26800.0, 850.0), "work_tileA/tileA_geom_8px.png"),
    "val": ((26800.0, 550.0, 27200.0, 850.0), "work_val/val_geom_8px.png"),
}
man = json.loads((config.QA_DIR / "tiles" / "manifest.json").read_text(encoding="utf-8"))
for t in man["tiles"]:
    if t["tile_id"] in ("T_r04_c01", "T_r02_c05", "T_r01_c06"):
        SPECS[t["tile_id"]] = (tuple(t["bbox_drawing"]), t["images"]["geom"])

lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
snap = {}
for name, (bbox, geom) in SPECS.items():
    gg = cv2.imread(str(config.QA_DIR / geom) if not geom.startswith("/") else geom,
                    cv2.IMREAD_GRAYSCALE)
    rects, _ = zone.tables_from_layout(lay, bbox, config.PX_PER_UNIT, gg.shape)
    table_mask = zone.make_mask(gg.shape, rects)
    fg = trace_tile.binarize(gg, mask=table_mask)
    fg, _ = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
    _labels, feats = objects_mod._component_features(fg, 1.0)
    snap[name] = {}
    for f in feats[1:]:
        cat, why = objects_mod._classify(f, 1.0)
        snap[name][str(f["comp_id"])] = {
            "cat": cat, "bbox": f["bbox_px"], "area": f["area_px"],
            "fill": f["fill"], "why": why}
Path(sys.argv[1]).write_text(json.dumps(snap, ensure_ascii=False, indent=1),
                             encoding="utf-8")
print("wrote", sys.argv[1])
