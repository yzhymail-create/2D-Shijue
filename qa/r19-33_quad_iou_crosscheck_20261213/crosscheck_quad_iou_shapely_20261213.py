# -*- coding: utf-8 -*-
"""quad_iou 与 shapely 交叉核对（R19-33 双查修补，2026-12-13）。

核对什么：12 块有 OCR 的图块里，全部无序对子中 quad_iou >= 0.5 的对子，
逐对与 shapely 的多边形 IoU 比对（最大绝对差）；同时复核 AABB 口径
（被压对上 AABB IoU 中位、AABB-NMS@0.5 压掉数）与无 box4 条目数。

shapely 仅核对用，未进 requirements、不是生成器依赖：本机用
  ~/workspace/.py312/python/bin/python3.12 -m pip install --target /tmp/shapely_check shapely
临时装 shapely 2.2.0（numpy 2.5.5 随装）；重跑前须先装好，并把安装目录
经环境变量 SHAPELY_PATH 传入（默认 /tmp/shapely_check）。

用法（项目根目录）：
  SHAPELY_PATH=/tmp/shapely_check ~/workspace/.py312/python/bin/python3.12 \
      qa/r19-33_quad_iou_crosscheck_20261213/crosscheck_quad_iou_shapely_20261213.py

预期输出（实测 2026-12-13，见同目录 crosscheck_output_20261213.txt）：
  对子 531 对、最大差 2.4e-13；AABB IoU 中位 0.5799；AABB-NMS 压 436 条、
  多边形 IoU 压 427 条；无 box4 条目 0。任一数对不上即退出码 1。
"""
import itertools
import json
import os
import statistics
import sys

sys.path.insert(0, "/home/hatch/workspace/harness_2d_reverse/code")
sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, os.environ.get("SHAPELY_PATH", "/tmp/shapely_check"))

import make_tile_audit_overlays as gen
from shapely.geometry import Polygon

BASE = "/home/hatch/workspace/harness_2d_reverse"
TILES = ["T_r%02d_c%02d" % (r, c) for r in range(4) for c in (2, 3, 4)]


def aabb_iou(a, b):
    ax0 = min(p[0] for p in a); ax1 = max(p[0] for p in a)
    ay0 = min(p[1] for p in a); ay1 = max(p[1] for p in a)
    bx0 = min(p[0] for p in b); bx1 = max(p[0] for p in b)
    by0 = min(p[1] for p in b); by1 = max(p[1] for p in b)
    iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    ih = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    ua = (ax1 - ax0) * (ay1 - ay0); ub = (bx1 - bx0) * (by1 - by0)
    return inter / (ua + ub - inter) if ua + ub - inter > 0 else 0.0


def aabb_nms_suppressed(entries):
    valid = []
    for idx, o in enumerate(entries):
        b4 = o.get("box4") or []
        if len(b4) == 4:
            valid.append((idx, o, [(float(x), float(y)) for x, y in b4]))
    order = sorted(valid, key=lambda t: (-float(t[1].get("confidence") or 0.0), t[0]))
    kept = []
    for _idx, _o, poly in order:
        if any(aabb_iou(poly, kp) >= gen.OCR_IOU_DEDUP for kp in kept):
            continue
        kept.append(poly)
    return len(valid) - len(kept)


def main():
    import shapely
    print("shapely", shapely.__version__)
    tot_entries = tot_nobox = tot_sup_poly = tot_sup_aabb = 0
    pairs = []          # (tile, i, j, quad_iou)
    aabb_on_pairs = []  # 与 pairs 一一对应的 AABB IoU
    maxdiff = 0.0
    for t in TILES:
        entries = json.load(open(os.path.join(BASE, "qa/tiles/%s/ocr_merged.json" % t)))
        tot_entries += len(entries)
        tot_nobox += sum(1 for o in entries if len(o.get("box4") or []) != 4)
        _kept, sup = gen.dedup_ocr_boxes(entries)
        tot_sup_poly += sup
        tot_sup_aabb += aabb_nms_suppressed(entries)
        polys = [[(float(x), float(y)) for x, y in o["box4"]]
                 for o in entries if len(o.get("box4") or []) == 4]
        sp = [Polygon(p) for p in polys]
        for (i, pa), (j, pb) in itertools.combinations(enumerate(polys), 2):
            qi = gen.quad_iou(pa, pb)
            if qi >= gen.OCR_IOU_DEDUP:
                sa, sb = sp[i], sp[j]
                union = sa.union(sb).area
                si = sa.intersection(sb).area / union if union > 0 else 0.0
                maxdiff = max(maxdiff, abs(qi - si))
                pairs.append((t, i, j, qi))
                aabb_on_pairs.append(aabb_iou(pa, pb))
    print("tiles", len(TILES), "entries", tot_entries, "no-box4", tot_nobox)
    print("poly-NMS suppressed", tot_sup_poly, " aabb-NMS suppressed", tot_sup_aabb)
    print("pairs quad_iou>=0.5:", len(pairs))
    print("shapely max diff: %.3e" % maxdiff)
    print("AABB IoU median over quad>=0.5 pairs: %.4f" % statistics.median(aabb_on_pairs))
    print("AABB IoU mean over quad>=0.5 pairs: %.4f" % statistics.mean(aabb_on_pairs))
    ok = (tot_entries == 9089 and tot_nobox == 0 and tot_sup_poly == 427
          and tot_sup_aabb == 436 and len(pairs) == 531 and maxdiff < 1e-9
          and abs(statistics.median(aabb_on_pairs) - 0.58) < 0.005)
    print("VERDICT", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
