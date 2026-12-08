# -*- coding: utf-8 -*-
"""第一里程碑实验入口（2026-12-02 用户批准，工程描述 v4.1 第 3 节）：

只验 4A 路径几何 + 4B 拓扑恢复 + 标记检测一对一计数；
不跑 OCR、不做命名绑定、不做长度绑定、不识别连接器孔位/回路表。

链与 run_steps5 的 S1~S4 同源（render3→layout 遮罩→objects 走廊→
trace4 走廊追踪→正式/候选双拓扑），S5/S6 以空 OCR 列表调用
bind2.build_entities2 只为得到与评价同模型的实体（无标签、无长度），
评价走 eval5.evaluate_spec（指标规范 v2）。参数一字未改，只在 config.py。

另附对照观察：Zhang-Suen A(p) 判据（自写实现，算法为公开判据，
非抄 extract-raster-network 代码）在走廊骨架上的原始节点像素计数，
与我方逻辑节点数对照，只报观察不作结论。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_milestone1.py tileA
      PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_milestone1.py val
真值不许改；val 为观察区，不称独立验证（R32）。
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from skimage.morphology import skeletonize

import anchors as anchors_mod
import bind2
import config
import eval5
import objects as objects_mod
import render3
import trace4
import trace_tile
import zone

TILES = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0), "work": "work_tileA",
              "prefix": "tileA", "truth": "truth_tileA.json",
              "zoom_drawing": (26480, 700, 26620, 800), "zoom_name": "N6"},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0), "work": "work_val",
            "prefix": "val", "truth": "truth_val.json",
            "zoom_drawing": (26880, 680, 27020, 780), "zoom_name": "N71"},
}


def load_gray(p):
    return cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)


def zs_ap_node_count(skel):
    """Zhang-Suen A(p) 判据自写实现（对照观察用）：

    对骨架每个前景像素数其 8 邻域中 0→1 跳变次数 A(p)：
    A(p)==1 为端点、A(p)>=3 为分支像素。返回 (端点像素数, 分支像素数)。
    这是像素级计数，未做簇合并，与逻辑节点数不可直接等同。
    """
    s = (skel > 0).astype(np.uint8)
    p = np.pad(s, 1)
    neigh = [p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:], p[2:, 2:],
             p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2], p[:-2, :-2]]
    ap = np.zeros_like(s)
    for i in range(8):
        ap += ((neigh[i] == 0) & (neigh[(i + 1) % 8] == 1)).astype(np.uint8)
    fg = s > 0
    return int(((ap == 1) & fg).sum()), int(((ap >= 3) & fg).sum())


def topology_overlay(gray, tr, out_png, crop_px=None):
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for a in tr["arcs"]:
        if a["spur"]:
            continue
        for (yy, xx) in a["pixels"][::2]:
            cv2.circle(vis, (int(xx), int(yy)), 2, (0, 140, 255), -1)
    for n in tr["logical_nodes"]:
        if n["kind"] == "J":
            cv2.circle(vis, (int(n["x"]), int(n["y"])), 12, (255, 0, 0), 3)
        else:
            cv2.circle(vis, (int(n["x"]), int(n["y"])), 8, (0, 200, 0), 2)
    if crop_px:
        cx1, cy1, cx2, cy2 = crop_px
        vis = vis[cy1:cy2, cx1:cx2]
    cv2.imwrite(str(out_png), vis)


def dangling_stats(entities, truth_path):
    """悬空端点：度数 1 的机器节点计数，及其中位置配上真值节点的个数。"""
    truth = eval5.load_truth(truth_path)
    pos_pairs, _c, _lm, _tb, _ties, _kn = eval5.match_nodes_spec(entities, truth)
    matched_mids = set(pos_pairs.values())
    deg = {}
    for s in entities["segments"]:
        for m in s["end_nodes"]:
            deg[m] = deg.get(m, 0) + 1
    dangling = [m for m, d in deg.items() if d == 1]
    return {
        "machine_nodes": len(entities["nodes"]),
        "machine_segments": len(entities["segments"]),
        "degree1_nodes": len(dangling),
        "degree1_matched_truth": sum(1 for m in dangling if m in matched_mids),
        "degree1_unmatched": sum(1 for m in dangling if m not in matched_mids),
        "position_matched_nodes": len(pos_pairs),
        "truth_nodes": len(truth["nodes"]),
    }


def main():
    tile = sys.argv[1] if len(sys.argv) > 1 else "tileA"
    T = TILES[tile]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.WORK_DIR = config.QA_DIR / T["work"]
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = T["bbox"]
    zx1, zy1, zx2, zy2 = T["zoom_drawing"]
    cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
    cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)
    crop = (cx1, cy1, cx2, cy2)
    out = {"tile": tile, "ts": ts, "scope": "第一里程碑：4A几何+标记检测+4B拓扑，无OCR/命名/长度"}

    # ---- S1 渲染（与 run_steps5 同）----
    full_png, geom_png, meta = render3.render_dual(T["bbox"], config.WORK_DIR, T["prefix"], ppu, "8px")
    gf, gg = load_gray(full_png), load_gray(geom_png)
    out["s1"] = {"shape": list(gf.shape), "fg_full": int((gf < 128).sum()),
                 "fg_geom": int((gg < 128).sum())}

    # ---- S2 layout 遮罩 ----
    layout_path = config.QA_DIR / "work_overview" / "layout.json"
    lay = zone.load_layout(layout_path)
    rects, _ids = zone.tables_from_layout(lay, T["bbox"], ppu, gg.shape)
    mask = zone.make_mask(gg.shape, rects)
    out["s2"] = {"table_rects": len(rects)}

    # ---- S2b 对象隔离 → 走廊 ----
    obj_list, corridor_mask, anchor_list, obj_stats = objects_mod.detect_objects(
        gg, mask, lay, T["bbox"], ppu, scale=1.0)
    out["s2b"] = {"objects": len(obj_list), "corridor_px": obj_stats["corridor_px"],
                  "objects_by_category": obj_stats["objects_by_category"]}

    # ---- 4A 走廊骨架（几何层）----
    fg = trace_tile.binarize(gg, mask=corridor_mask)
    fg, n_removed = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    zs_ep, zs_br = zs_ap_node_count(skel)
    out["s4a_geometry"] = {
        "foreground_px": int((fg > 0).sum()), "removed_small": int(n_removed),
        "skeleton_px": int((skel > 0).sum()),
        "junction_px_deg3": int(((deg >= 3) & (skel > 0)).sum()),
        "endpoints_deg1": int(((deg == 1) & (skel > 0)).sum()),
        "zs_ap_endpoint_px": zs_ep, "zs_ap_branch_px": zs_br,
    }
    skel_vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    skel_vis[skel > 0] = (0, 0, 255)
    skel_png = config.QA_DIR / ("%s_m1_geometry_overlay_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(skel_png), skel_vis)
    skel_zoom = config.QA_DIR / ("%s_m1_geometry_overlay_zoom_%s_%s.png" % (T["prefix"], T["zoom_name"], ts))
    cv2.imwrite(str(skel_zoom), skel_vis[cy1:cy2, cx1:cx2])
    out["s4a_geometry"]["overlay"] = skel_png.name
    out["s4a_geometry"]["overlay_zoom"] = skel_zoom.name

    # ---- 标记检测一对一（R43，只报数）----
    anchor_metrics = anchors_mod.anchor_metrics_one_to_one(
        anchor_list, config.CODE_DIR / T["truth"], T["bbox"], ppu)
    out["anchors"] = {"stats": obj_stats["anchor_stats_on_corridor"],
                      "metrics_one_to_one": anchor_metrics}

    # ---- 4B 双拓扑（无 OCR：entities 只取几何节点/段）----
    tr_raw = trace4.trace_corridor(gg, corridor_mask, scale=1.0)
    tr_formal, formal_stats = trace4.build_formal_topology(tr_raw)
    tr_cand, fstats = trace4.filter_by_anchors(tr_raw, anchor_list, gg.shape, scale=1.0)
    out["s4b_raw"] = {"logical_nodes": len(tr_raw["logical_nodes"]),
                      "arcs": len(tr_raw["arcs"]), "stats": tr_raw["stats"]}
    out["s4b_formal_stats"] = formal_stats
    out["s4b_candidate_stats"] = fstats

    for tag, tr, kind in (("formal", tr_formal, "正式拓扑"),
                          ("candidate", tr_cand, "候选拓扑（未确认语义）")):
        entities = bind2.build_entities2(tr, [], ppu, bbox=T["bbox"], table_rects=rects, topology_kind=kind)
        metrics = eval5.evaluate_spec(entities, config.CODE_DIR / T["truth"], ppu, bbox=T["bbox"],
                                      filter_stats=fstats if tag == "candidate" else None)
        out["eval_" + tag] = metrics
        out["dangling_" + tag] = dangling_stats(entities, config.CODE_DIR / T["truth"])
        full_png_o = config.QA_DIR / ("%s_m1_topology_overlay_%s_%s.png" % (T["prefix"], tag, ts))
        zoom_png_o = config.QA_DIR / ("%s_m1_topology_overlay_%s_zoom_%s_%s.png" % (T["prefix"], tag, T["zoom_name"], ts))
        topology_overlay(gg, tr, full_png_o)
        topology_overlay(gg, tr, zoom_png_o, crop_px=crop)
        out["overlay_" + tag] = full_png_o.name
        out["overlay_" + tag + "_zoom"] = zoom_png_o.name

    out_path = config.WORK_DIR / ("milestone1_%s.json" % ts)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def mline(tag):
        m = out["eval_" + tag]
        d = out["dangling_" + tag]
        return ("%s: 节点位置配对 %d/%d (完整TP %s, FP %s) | 边 TP %s FP(误连) %s FN %s 可比 %s | "
                "度1节点 %d (配真值 %d / 未配 %d)" % (
                    tag, d["position_matched_nodes"], d["truth_nodes"],
                    m.get("node_tp"), m.get("node_fp"),
                    m.get("edge_tp"), m.get("edge_fp"), m.get("edge_fn"),
                    m.get("comparable_edges"),
                    d["degree1_nodes"], d["degree1_matched_truth"], d["degree1_unmatched"]))

    print("== %s 第一里程碑（4A+4B，无OCR）ts=%s ==" % (tile, ts))
    print("4A 骨架:", out["s4a_geometry"])
    print("锚点:", out["anchors"]["stats"], "| 覆盖率", anchor_metrics["detection_coverage"],
          "可用率", anchor_metrics["topology_usable_rate"])
    print(mline("formal"))
    print(mline("candidate"))
    print("产物:", out_path)


if __name__ == "__main__":
    main()
