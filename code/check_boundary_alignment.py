# -*- coding: utf-8 -*-
"""相邻块边界交点对位核查（R53 验收抽查，2026-12-05）。

读各块最新 channel_fix JSON 的 boundary_continuation 与最终骨架
PNG：对每一对 bbox 相交（或共边）的块 A/B，把 A 的边界穿越点
整图坐标换算到 B 的像素坐标，量它到 B 最终骨架的距离（px 与
图纸单位）。同一条物理线在两块里应落在同一整图位置，距离即
对位误差；只报数不判对错（接续正确性证明在第 6 步合并里程
碑，见工程描述第 3 步）。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 \
    check_boundary_alignment.py [--tiles tileA,val,...]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np

import config

DEFAULT_TILES = ["tileA", "val", "T_r04_c01", "T_r01_c06",
                 "T_r03_c01", "T_r04_c02", "T_r02_c05", "T_r03_c05"]
WORK = {"tileA": "work_tileA", "val": "work_val"}


def work_dir(tile):
    return config.QA_DIR / WORK.get(tile, "work_%s" % tile)


def latest_json(tile):
    cands = sorted(work_dir(tile).glob("channel_fix_*.json"))
    for p in reversed(cands):
        d = json.loads(p.read_text(encoding="utf-8"))
        if "boundary_continuation" in d:
            return p, d
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiles", default=",".join(DEFAULT_TILES))
    args = ap.parse_args()
    tiles = [t.strip() for t in args.tiles.split(",") if t.strip()]

    runs = {}
    for t in tiles:
        p, d = latest_json(t)
        assert d is not None, "%s 无带 boundary_continuation 的运行" % t
        skel = cv2.imread(str(work_dir(t) / d["skeleton_final_png"]),
                          cv2.IMREAD_GRAYSCALE)
        assert skel is not None, "%s 缺骨架 PNG" % t
        runs[t] = {"json": p, "data": d, "skel": skel,
                   "dist": cv2.distanceTransform(
                       (skel == 0).astype(np.uint8), cv2.DIST_L2, 5),
                   "bbox": d["boundary_continuation"]
                   ["tile_bbox_drawing"]}
        bc = d["boundary_continuation"]
        print("%s run=%s 穿越点%d 边界线段%d 边界节点%d 重叠对象%d"
              % (t, d["run_id"], len(bc["boundary_crossings"]),
                 len(bc["boundary_near_segments"]),
                 len(bc["boundary_near_nodes"]),
                 len(bc["overlap_objects"])))

    ppu = config.PX_PER_UNIT
    tol = config.BOUNDARY_ALIGN_TOL_PX

    def check(a, b):
        """A 的穿越点（落在 B bbox 内）到 B 骨架的距离。"""
        bx1, by1, bx2, by2 = runs[b]["bbox"]
        H, W = runs[b]["skel"].shape
        dists = []
        for c in runs[a]["data"]["boundary_continuation"][
                "boundary_crossings"]:
            dx, dy = c["drawing"]
            if not (bx1 <= dx <= bx2 and by1 <= dy <= by2):
                continue
            px = int(round((dx - bx1) * ppu))
            py = int(round((by2 - dy) * ppu))
            px = min(max(px, 0), W - 1)
            py = min(max(py, 0), H - 1)
            dists.append((c["id"], float(runs[b]["dist"][py, px])))
        return dists

    print("\n== 相邻块交点对位（距离：px，8px=1图纸单位）==")
    all_d = []
    for a in tiles:
        for b in tiles:
            if a == b:
                continue
            ds = check(a, b)
            if not ds:
                continue
            vals = [v for _i, v in ds]
            all_d += vals
            print("%s -> %s: n=%d 均值%.2f 最大%.2f 超%dpx %d 个 %s"
                  % (a, b, len(vals), float(np.mean(vals)),
                     float(np.max(vals)), tol,
                     sum(1 for v in vals if v > tol),
                     [(i, round(v, 1)) for i, v in ds if v > tol]))
    if all_d:
        print("合计 n=%d 均值%.2f 最大%.2f 超%dpx %d 个"
              % (len(all_d), float(np.mean(all_d)),
                 float(np.max(all_d)), tol,
                 sum(1 for v in all_d if v > tol)))


if __name__ == "__main__":
    main()
