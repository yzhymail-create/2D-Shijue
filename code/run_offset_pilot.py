# -*- coding: utf-8 -*-
"""R54 二次偏移分切试点（2026-12-05 用户开工令）。

在第一次分切网格（run_tiling.build_manifest 同款轴位置）基础上
整体偏移半个步长（x +170、y +120 图纸单位 = 步长 340x240 的一半），
生成偏移块清单 qa/tiles_offset/manifest.json（块号 T2_rXX_cXX），
只保留与试点区 tileA（26400,550,26800,850）相交的块，逐块三图
渲染（render3.render_dual，与第一次分切同款）。识别走
run_channel_fix.py --tile T2_...（零参数改动，R53 五项照常输出；
tile_spec 已扩展为同时查偏移 manifest）。

重点验证：tileA 的 CZ07（图边卡扣、单侧阻断）在偏移块中是否
落入块内、通道能否接续。触发原因（R54）：CZ07 单侧阻断待跨块
+ 人工指定试点，记入偏移块清单 meta。

用法：
  python3 run_offset_pilot.py manifest
  python3 run_offset_pilot.py render
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
import layout as layout_mod
import render3
from run_tiling import _axis_positions, _intersect_area, load_gray, \
    primary_formboard_bbox, OVERVIEW_GEOM

OFFSET_DIR = config.QA_DIR / "tiles_offset"
OFFSET_DX = 170.0   # 半个步长（340/2）
OFFSET_DY = 120.0   # 半个步长（240/2）
PILOT_BBOX = [26400.0, 550.0, 26800.0, 850.0]  # tileA


def build_offset_manifest():
    layout = json.loads(
        (config.QA_DIR / "work_overview" / "layout.json")
        .read_text(encoding="utf-8"))
    fb, fb_id = primary_formboard_bbox(layout)
    fx1, fy1, fx2, fy2 = fb
    xs = _axis_positions(fx1 + OFFSET_DX, fx2, config.TILE_W_UNITS,
                         config.TILE_OVERLAP_UNITS)
    ys_top = _axis_positions(fy1 + OFFSET_DY, fy2, config.TILE_H_UNITS,
                             config.TILE_OVERLAP_UNITS)
    ys = list(reversed(ys_top))
    ov = load_gray(OVERVIEW_GEOM)
    ob = [float(v) for v in layout["meta"]["overview_bbox_drawing"]]
    tiles = []
    for r, y1 in enumerate(ys):
        for c, x1 in enumerate(xs):
            bbox = [x1, y1, x1 + config.TILE_W_UNITS,
                    y1 + config.TILE_H_UNITS]
            if _intersect_area(bbox, PILOT_BBOX) <= 0:
                continue
            tid = "T2_r%02d_c%02d" % (r, c)
            px1 = int(round(bbox[0] - ob[0])); px2 = int(round(bbox[2] - ob[0]))
            py1 = int(round(ob[3] - bbox[3])); py2 = int(round(ob[3] - bbox[1]))
            px1, py1 = max(px1, 0), max(py1, 0)
            px2, py2 = min(px2, ov.shape[1]), min(py2, ov.shape[0])
            sub = ov[py1:py2, px1:px2]
            ink = float((sub < 128).mean()) if sub.size else 0.0
            zones_ov = []
            tile_area = config.TILE_W_UNITS * config.TILE_H_UNITS
            nonform_area = 0.0
            for z in layout["zones"]:
                ia = _intersect_area(
                    bbox, [float(v) for v in z["bbox_drawing"]])
                if ia <= 0:
                    continue
                zones_ov.append({"zone_id": z["zone_id"],
                                 "category": z["category"],
                                 "category_cn": z["category_cn"],
                                 "overlap_units2": round(ia, 1)})
                if z["category"] in (layout_mod.CAT_BIG_TABLE,
                                     layout_mod.CAT_TITLE,
                                     layout_mod.CAT_NOTES):
                    nonform_area += ia
            tiles.append({
                "tile_id": tid, "row": r, "col": c,
                "bbox_drawing": [round(v, 1) for v in bbox],
                "neighbors": {
                    "N": "T2_r%02d_c%02d" % (r - 1, c) if r > 0 else None,
                    "S": "T2_r%02d_c%02d" % (r + 1, c) if r < len(ys) - 1 else None,
                    "W": "T2_r%02d_c%02d" % (r, c - 1) if c > 0 else None,
                    "E": "T2_r%02d_c%02d" % (r, c + 1) if c < len(xs) - 1 else None,
                },
                "images": {"full": None, "geom": None, "rgb": None},
                "zones_overlap": zones_ov,
                "nonformboard_frac": round(min(nonform_area / tile_area, 1.0), 3),
                "ink_ratio_overview": round(ink, 5),
                "status": "pending",
                # 状态机（GPT R54 复审 P1-4）：分阶段状态分开记，
                # status 为汇总态 pending/rendered/recognized/
                # partial/failed/reviewed；stats 无值时写原因。
                "render_status": "pending",
                "recognition_status": "pending",
                "continuation_status": "pending",
                "review_status": "not_reviewed",
                "stats": None,
                "stats_missing_reason": "尚未渲染/识别",
            })
    return {
        "generated_at": datetime.now().isoformat(),
        "kind": "offset_pilot_R54",
        "offset_dx_units": OFFSET_DX, "offset_dy_units": OFFSET_DY,
        "trigger": "tileA CZ07 单侧阻断待跨块（R54 触发口径）+ 人工指定试点",
        "pilot_bbox_drawing": PILOT_BBOX,
        "formboard_zone_id": fb_id,
        "formboard_bbox_drawing": fb,
        "tile_w_units": config.TILE_W_UNITS,
        "tile_h_units": config.TILE_H_UNITS,
        "overlap_units": config.TILE_OVERLAP_UNITS,
        "px_per_unit": config.PX_PER_UNIT,
        "n_tiles": len(tiles),
        "tiles": tiles,
    }


def save(man):
    OFFSET_DIR.mkdir(parents=True, exist_ok=True)
    (OFFSET_DIR / "manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")


def load():
    return json.loads((OFFSET_DIR / "manifest.json")
                      .read_text(encoding="utf-8"))


def render(man):
    for t in man["tiles"]:
        if t["status"] in ("rendered", "recognized"):
            print("skip rendered", t["tile_id"], flush=True)
            continue
        t0 = time.time()
        work = OFFSET_DIR / t["tile_id"]
        full, geom, meta = render3.render_dual(
            tuple(t["bbox_drawing"]), work, t["tile_id"],
            config.PX_PER_UNIT, "8px")
        t["images"] = {"full": str(full), "geom": str(geom),
                       "rgb": meta["output_rgb_png"]}
        t["render_meta"] = {"width_px": meta["width_px"],
                            "height_px": meta["height_px"],
                            "entities_kept_full": meta["entities_kept_full"],
                            "elapsed_s": round(time.time() - t0, 1)}
        t["status"] = "rendered"
        t["render_status"] = "rendered"
        t["stats_missing_reason"] = "已渲染、尚未识别"
        save(man)
        print("rendered %s %.1fs" % (t["tile_id"], time.time() - t0),
              flush=True)
    return man


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "manifest"
    if mode == "manifest":
        man = build_offset_manifest()
        save(man)
        for t in man["tiles"]:
            print(t["tile_id"], t["bbox_drawing"],
                  "ink=%.4f" % t["ink_ratio_overview"])
        print("n_tiles", man["n_tiles"])
    elif mode == "render":
        render(load())
    else:
        raise SystemExit("用法: run_offset_pilot.py manifest|render")
