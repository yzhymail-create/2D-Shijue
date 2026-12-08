# -*- coding: utf-8 -*-
"""探针 probe_practice1c（单图练习1阈值证据，审查Y-2补入仓）。

目的：留存 CLIP_ZONE_JE_MIN=35 的分离证据——同一口径（61px窗内
骨架分支+端点像素数 S）下，各已知对象位置的 S 实测值：
卡扣详图区（应高）、IPS方块/N圈/TERM锚点/真分支点（应低）。
与 run_practice1 同一渲染像素、同一走廊前景，纯像素，不读真值。
产物：qa/work_tileA/probe_practice1c_<ts>.json
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 probe_practice1c.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np

import config
import objects as objects_mod
import trace_tile
import zone


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.WORK_DIR = config.QA_DIR / "work_tileA"
    ppu = config.PX_PER_UNIT
    BBOX = config.TILEA_BBOX
    gg = cv2.imread(str(config.WORK_DIR / "tileA_geom_8px.png"),
                    cv2.IMREAD_GRAYSCALE)
    assert gg is not None, "缺 tileA_geom_8px.png，先跑渲染"

    lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
    rects, _ = zone.tables_from_layout(lay, BBOX, ppu, gg.shape)
    table_mask = zone.make_mask(gg.shape, rects)
    _objs, corridor_mask, anchor_list, _stats = objects_mod.detect_objects(
        gg, table_mask, lay, BBOX, ppu, scale=1.0)
    zones, zone_mask, fg, skel = objects_mod.detect_clip_detail_zones(
        gg, corridor_mask, scale=1.0)

    # 与 detect_clip_detail_zones 同口径的 S 密度图
    deg = trace_tile.neighbor_degree(skel)
    jpx = ((deg >= 3) & (skel > 0)).astype(np.float32)
    epx = ((deg == 1) & (skel > 0)).astype(np.float32)
    W = config.CLIP_ZONE_WINDOW_PX
    S = cv2.boxFilter(jpx + epx, -1, (W, W), normalize=False)

    def s_at(cx, cy, r=4):
        """锚点中心小邻域内 S 最大值（中心像素口径的稳健版）。"""
        y0, y1 = max(int(cy) - r, 0), min(int(cy) + r + 1, S.shape[0])
        x0, x1 = max(int(cx) - r, 0), min(int(cx) + r + 1, S.shape[1])
        return round(float(S[y0:y1, x0:x1].max()), 1)

    out = {"probe": "probe_practice1c", "ts": ts, "tile": "tileA",
           "window_px": W, "threshold": config.CLIP_ZONE_JE_MIN,
           "note": "S=61px窗内骨架分支+端点像素数；锚点S取中心±4px邻域最大值",
           "clip_zones": [{"zone_id": z["zone_id"], "max_je": z["max_je"],
                           "margin_over_threshold":
                           round(z["max_je"] - config.CLIP_ZONE_JE_MIN, 1)}
                          for z in zones],
           "anchors": {}}
    for kind in ("IPS", "N", "TERM"):
        vals = [s_at(a["cx"], a["cy"]) for a in anchor_list
                if a["kind"] == kind]
        out["anchors"][kind] = {"count": len(vals), "S_values": vals,
                                "max_S": max(vals) if vals else None}

    # 区外真分支点：deg>=3 骨架像素连通簇质心处 S（排除区内与锚点近旁）
    bp = ((deg >= 3) & (skel > 0) & (zone_mask == 0)).astype(np.uint8)
    nb, blab, _bs, bcents = cv2.connectedComponentsWithStats(bp, connectivity=8)
    bp_vals = [s_at(bcents[i][0], bcents[i][1]) for i in range(1, nb)]
    out["branch_points_outside_zones"] = {
        "clusters": len(bp_vals), "S_values": bp_vals,
        "max_S": max(bp_vals) if bp_vals else None}

    path = config.WORK_DIR / ("probe_practice1c_%s.json" % ts)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print("产物:", path)
    print("卡扣区 max_je:", [(c["zone_id"], c["max_je"]) for c in out["clip_zones"]])
    for k, v in out["anchors"].items():
        print(k, "max_S=", v["max_S"], "n=", v["count"])
    print("区外分支点 max_S=", out["branch_points_outside_zones"]["max_S"],
          "簇=", out["branch_points_outside_zones"]["clusters"])


if __name__ == "__main__":
    main()
