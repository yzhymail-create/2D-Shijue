# -*- coding: utf-8 -*-
"""R54 试点对位比较：tileA（第一次分切）vs 偏移块（第二次分切）。

同一物理位置在两套分切下的骨架/节点/卡扣区状态对位统计：
- 骨架：两套最终骨架映射到整图坐标（8px/单位），在交叠区内
  逐像素比较（一致/仅A/仅B），并按 2px 容差（膨胀）再报一版；
- 节点：眼圈节点整图坐标 25 单位（200px）内配对，报配对数、
  距离、仅A/仅B；
- 卡扣区：按整图中心 30 单位配对，报状态一致/冲突/仅一侧；
- CZ07 专项：tileA 中 CZ07 整图位置在偏移块中的区状态与节点。
输出 JSON + 控制台摘要。只读比较，不改任何识别结果。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np

import config

PPU = config.PX_PER_UNIT


def latest_json(work):
    fs = sorted((config.QA_DIR / work).glob("channel_fix_*.json"))
    return json.loads(fs[-1].read_text(encoding="utf-8")), fs[-1].name


def skel_canvas(d, work, canvas):
    """把一块的最终骨架贴到整图坐标画布（原点为画布左上整图坐标）。"""
    bc = d["boundary_continuation"]
    bx1, by1, bx2, by2 = bc["tile_bbox_drawing"]
    ox, oy = canvas["origin"]
    sk = cv2.imread(str(config.QA_DIR / work / d["skeleton_final_png"]),
                    cv2.IMREAD_GRAYSCALE)
    x0 = int(round((bx1 - ox) * PPU))
    y0 = int(round((oy - by2) * PPU))
    h, w = sk.shape
    canvas["img"][y0:y0 + h, x0:x0 + w] |= (sk > 0)
    return (x0, y0, x0 + w, y0 + h)


def main():
    tileA, nameA = latest_json("work_tileA")
    off = json.loads((config.QA_DIR / "tiles_offset" / "manifest.json")
                     .read_text(encoding="utf-8"))
    off_ids = [t["tile_id"] for t in off["tiles"]]
    results = {}
    for tid in off_ids:
        try:
            results[tid] = latest_json("work_%s" % tid)
        except Exception as e:
            print("skip", tid, e)
    # 整图画布：覆盖 tileA 与全部偏移块
    boxes = [tileA["boundary_continuation"]["tile_bbox_drawing"]]
    for tid, (d, _) in results.items():
        boxes.append(d["boundary_continuation"]["tile_bbox_drawing"])
    ox = min(b[0] for b in boxes); oy = max(b[3] for b in boxes)
    W = int(round((max(b[2] for b in boxes) - ox) * PPU))
    H = int(round((oy - min(b[1] for b in boxes)) * PPU))
    canA = {"origin": (ox, oy), "img": np.zeros((H, W), bool)}
    canB = {"origin": (ox, oy), "img": np.zeros((H, W), bool)}
    rectA = skel_canvas(tileA, "work_tileA", canA)
    rectsB = {}
    for tid, (d, _) in results.items():
        rectsB[tid] = skel_canvas(d, "work_%s" % tid, canB)
    # 交叠区 = tileA 矩形 ∩ 偏移块并集
    maskB = np.zeros((H, W), bool)
    for (x0, y0, x1, y1) in rectsB.values():
        maskB[y0:y1, x0:x1] = True
    x0, y0, x1, y1 = rectA
    inter = np.zeros((H, W), bool); inter[y0:y1, x0:x1] = True
    inter &= maskB
    A = canA["img"] & inter; B = canB["img"] & inter
    both = int((A & B).sum()); onlyA = int((A & ~B).sum())
    onlyB = int((B & ~A).sum())
    # 2px 容差：A 膨胀后 B 的覆盖率与反之
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    Ad = cv2.dilate(A.astype(np.uint8), k) > 0
    Bd = cv2.dilate(B.astype(np.uint8), k) > 0
    covB = float((B & Ad).sum()) / max(int(B.sum()), 1)
    covA = float((A & Bd).sum()) / max(int(A.sum()), 1)

    # 节点配对（整图坐标，25 单位容差贪心一对一）
    def nodes(d):
        return [(n["node_id"], n["entity_center"]["x"],
                 n["entity_center"]["y"]) for n in d["clip_eyelet_nodes"]]
    nA = nodes(tileA)
    nB = []
    for tid, (d, _) in results.items():
        for nid, x, y in nodes(d):
            nB.append(("%s/%s" % (tid, nid), x, y))
    pairs, used = [], set()
    for ida, xa, ya in nA:
        best = None
        for j, (idb, xb, yb) in enumerate(nB):
            if j in used:
                continue
            dist = float(np.hypot(xa - xb, ya - yb))
            if dist <= 25.0 and (best is None or dist < best[0]):
                best = (dist, j)
        if best:
            used.add(best[1])
            pairs.append({"A": ida, "B": nB[best[1]][0],
                          "dist_units": round(best[0], 2)})
    only_nA = [i for i, _, _ in nA if i not in {p["A"] for p in pairs}]
    only_nB = [nB[j][0] for j in range(len(nB)) if j not in used]

    # 卡扣区配对（中心整图坐标 30 单位）
    def zones(d):
        out = []
        bc = d["boundary_continuation"]
        bx1, by1, bx2, by2 = bc["tile_bbox_drawing"]
        for z in d["channels"]:
            x, y, w, h = z["bbox_px"]
            cx = bx1 + (x + w / 2) / PPU
            cy = by2 - (y + h / 2) / PPU
            out.append((z["zone_id"], cx, cy, z["status"]))
        return out
    zA = zones(tileA)
    zB = []
    for tid, (d, _) in results.items():
        for zid, cx, cy, st in zones(d):
            zB.append(("%s/%s" % (tid, zid), cx, cy, st))
    zpairs, zused = [], set()
    for ida, xa, ya, sa in zA:
        best = None
        for j, (idb, xb, yb, sb) in enumerate(zB):
            if j in zused:
                continue
            dist = float(np.hypot(xa - xb, ya - yb))
            if dist <= 30.0 and (best is None or dist < best[0]):
                best = (dist, j)
        if best:
            zused.add(best[1])
            sb = zB[best[1]][3]
            zpairs.append({"A": ida, "B": zB[best[1]][0],
                           "dist_units": round(best[0], 2),
                           "status_A": sa, "status_B": sb,
                           "agree": sa.split("（")[0] == sb.split("（")[0]})
    only_zA = [i for i, _, _, _ in zA if i not in {p["A"] for p in zpairs}]
    only_zB = [zB[j][0] for j in range(len(zB)) if j not in zused]

    # CZ07 专项：tileA CZ07 中心整图坐标
    cz07 = [z for z in zA if z[0] == "CZ07"]
    cz07_info = {"tileA": cz07[0][1:] if cz07 else None,
                 "matched": [p for p in zpairs if p["A"] == "CZ07"]}

    out = {
        "tileA_run": nameA,
        "offset_runs": {tid: n for tid, (_, n) in results.items()},
        "skeleton_overlap_px": {"both": both, "only_tileA": onlyA,
                                "only_offset": onlyB,
                                "tileA_total_in_overlap": int(A.sum()),
                                "offset_total_in_overlap": int(B.sum()),
                                "cov_offset_by_tileA_2px": round(covB, 4),
                                "cov_tileA_by_offset_2px": round(covA, 4)},
        "nodes": {"tileA": len(nA), "offset": len(nB),
                  "paired": len(pairs), "pairs": pairs,
                  "only_tileA": only_nA, "only_offset": only_nB},
        "zones": {"tileA": len(zA), "offset": len(zB),
                  "paired": len(zpairs), "pairs": zpairs,
                  "only_tileA": only_zA, "only_offset": only_zB},
        "CZ07": cz07_info,
    }
    p = config.QA_DIR / "tiles_offset" / "compare_tileA_vs_offset.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    print(json.dumps(out["skeleton_overlap_px"], ensure_ascii=False))
    print("nodes paired", len(pairs), "/", len(nA), "offset", len(nB),
          "onlyA", only_nA, "onlyB", only_nB)
    print("zones paired", len(zpairs), "/", len(zA), "offset", len(zB))
    for p_ in zpairs:
        print(" ", p_)
    print("only_zA", only_zA)
    print("only_zB", only_zB)
    print("CZ07", cz07_info)


if __name__ == "__main__":
    main()
