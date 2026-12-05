# -*- coding: utf-8 -*-
"""R55 跨块拼接原型（2026-12-05，用户批准：先拼接后合流水线）。

小范围：tileA + T2_r02_c02 + T2_r03_c02 + T2_r03_c03（已有新链
channel_fix 结果，互有重叠，含 CZ07 五观测中的四块）。

做法（GPT 偏移分块与全图整合策略 §4/§5、完整方案复审 P0-2）：
1. 全局观测注册表：每块的弧/弧端点（交点）/卡扣眼圈节点/卡扣区/
   边界穿越点全部登记为观测（observation_id=run+tile+local id、
   整图坐标、来源 JSON 哈希）。原始观测只读，不改写。
2. 候选边：中心/端点距离只做召回；弧可归并（compatible）须叠加
   曲线级双向距离（对称 Chamfer/Hausdorff）、端点切线方向、边界
   穿越方向、同 tile 互斥与反证检查；交点（弧端点）是点、无曲线
   可比，compatible=距离 + 度数一致性（度数相等或差<=1，
   config.STITCH_JUNCTION_DEGREE_DIFF_MAX，自家审查 R55 Y-2
   2026-12-05）；分项证据逐项输出。
3. 全局对象：受约束完全连接成组（组内两两 compatible 才同组，
   不用 DSU 传递合并）；每组一个 global id + source_observations
   + merge_status 六状态（confirmed/probable/ambiguous/conflict/
   unmatched/rejected）。无真值验收前永不输出 confirmed；
   probable 不自动转 confirmed。
4. 全局图：全局交点（弧端点组）为顶点、全局弧为边；眼圈节点
   挂在弧上登记（R34 不切段）。输出完整路径序列候选、分支终端
   清单、未接通清单（带原因）。不算主干（R57）。
5. 整图坐标回绘图：按 merge_status 着色（confirmed 绿/probable
   蓝/ambiguous 黄/conflict 红/unmatched 灰）。

GPT R55 第二轮复核整改（2026-12-05）：
- P0-1 BX 进全局图：BX 先关联本 tile 弧端点（associate_bx），再
  找对侧（重合 BX 或穿过该点的弧，三段式 arc_A.end→BX_A→BX_B→
  arc_B.end），双方都有有效全局弧才建 continuation edge；接续边
  进全局邻接影响路径遍历。重复弧归并与相邻段接续分开两种关系。
- P1-1 节点 compatible 加中心距离约束（node_pair_evidence，
  召回与 compatible 分开，逐项输出阈值）。
- P1-2 node_attach 改折线最近投影 + 最大关联距离，超限
  unattached 不强挂（project_point_to_polyline）。
- P1-4 路径序列状态继承组成弧/交点/接续边，输出证据链，
  未确认连接的序列不标 confirmed。

产物落 qa/stitch_pilot/，原始观测不可变（本脚本只读上游 JSON/PNG）。
用法：PYTHONPATH=<pylibs> python3 stitch_pilot.py
"""
import hashlib
import json
import math
import os
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import grouping_utils
import skel_utils
import trace_tile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa" / "stitch_pilot"
PPU = config.PX_PER_UNIT

TILES = [
    ("tileA", "qa/work_tileA/channel_fix_20261204_233711.json"),
    ("T2_r02_c02", "qa/work_T2_r02_c02/channel_fix_20261204_235927.json"),
    ("T2_r03_c02", "qa/work_T2_r03_c02/channel_fix_20261205_000021.json"),
    ("T2_r03_c03", "qa/work_T2_r03_c03/channel_fix_20261205_000035.json"),
]


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def px_to_drawing(px, py, bbox):
    x1, y1, x2, y2 = bbox
    return [x1 + px / PPU, y2 - py / PPU]


def tangent_at(points_px, at_start, k=8):
    """端点切线（像素坐标，单位向量；方向取朝弧外）。"""
    pts = points_px if at_start else points_px[::-1]
    if len(pts) < 2:
        return None
    j = min(k, len(pts) - 1)
    dx = pts[0][1] - pts[j][1]
    dy = pts[0][0] - pts[j][0]
    n = math.hypot(dx, dy)
    if n == 0:
        return None
    return [dx / n, dy / n]


def angle_deg(v1, v2, undirected=True):
    if v1 is None or v2 is None:
        return None
    c = abs(v1[0] * v2[0] + v1[1] * v2[1]) if undirected else (
        v1[0] * v2[0] + v1[1] * v2[1])
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def sample_polyline(pts, step):
    if len(pts) <= 2:
        return list(pts)
    out = [pts[0]]
    acc = 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        acc += d
        if acc >= step:
            out.append(b)
            acc = 0.0
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def curve_metrics(pa, pb):
    """两条折线（整图坐标，单位=图纸单位）的双向距离指标，换算 px。"""
    sa = sample_polyline(pa, config.STITCH_CURVE_SAMPLE_STEP_PX / PPU)
    sb = sample_polyline(pb, config.STITCH_CURVE_SAMPLE_STEP_PX / PPU)
    if not sa or not sb:
        return None
    A = np.array(sa)
    B = np.array(sb)
    d = np.sqrt(((A[:, None, :] - B[None, :, :]) ** 2).sum(-1)) * PPU
    da = d.min(axis=1)
    db = d.min(axis=0)
    chamfer = float((da.mean() + db.mean()) / 2)
    haus = float(max(da.max(), db.max()))
    overlap = float((da <= config.STITCH_CURVE_CHAMFER_MAX_PX).mean()
                    + (db <= config.STITCH_CURVE_CHAMFER_MAX_PX).mean()) / 2
    return {"chamfer_px": round(chamfer, 2), "hausdorff_px": round(haus, 2),
            "overlap_frac": round(overlap, 3),
            "n_samples_a": len(sa), "n_samples_b": len(sb)}


def px_tangent_to_drawing(t):
    """像素坐标切线（[dx, dy_图行]，y 向下）→ 图纸坐标（y 向上）。"""
    if t is None:
        return None
    return [t[0], -t[1]]


def project_point_to_polyline(pt, pts):
    """点到折线（整图坐标）的最近投影（GPT R55 第二轮复核 P1-2）。

    返回 dict：dist_units（最短距离，图纸单位）、projection（投影点）、
    segment_index（投影所在段下标，段 i 连接 pts[i]-pts[i+1]）、
    t（段内参数 0~1）、arc_length_pos_px（投影点沿折线弧长位置，px）、
    tangent_drawing（投影段方向单位向量，图纸坐标）。
    pts 少于 2 点返回 None。"""
    if len(pts) < 2:
        return None
    best = None
    cum = 0.0
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        vx, vy = bx - ax, by - ay
        seg_len = math.hypot(vx, vy)
        if seg_len == 0:
            continue
        t = ((pt[0] - ax) * vx + (pt[1] - ay) * vy) / (seg_len * seg_len)
        t = max(0.0, min(1.0, t))
        px, py = ax + t * vx, ay + t * vy
        d = math.hypot(pt[0] - px, pt[1] - py)
        if best is None or d < best["dist_units"]:
            best = {"dist_units": d, "projection": [px, py],
                    "segment_index": i, "t": t,
                    "arc_length_pos_px": (cum + t * seg_len) * PPU,
                    "tangent_drawing": [vx / seg_len, vy / seg_len]}
        cum += seg_len
    return best


def polyline_length_px(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(pts, pts[1:])) * PPU


def load_tile(tile_id, rel_json):
    jp = ROOT / rel_json
    d = json.loads(jp.read_text(encoding="utf-8"))
    bc = d["boundary_continuation"]
    bbox = bc["tile_bbox_drawing"]
    skel_path = jp.parent / d["skeleton_final_png"]
    skel = cv2.imread(str(skel_path), cv2.IMREAD_GRAYSCALE)
    assert skel is not None, skel_path
    skel = (skel > 0).astype(np.uint8)
    deg = trace_tile.neighbor_degree(skel)
    _, arcs = skel_utils.build_arc_table(skel, deg)
    return {
        "tile": tile_id, "run_id": d["run_id"], "json": d,
        "json_path": rel_json, "json_sha256": sha256_file(jp),
        "skel_path": str(skel_path.relative_to(ROOT)),
        "skel_sha256": sha256_file(skel_path),
        "bbox": bbox, "skel": skel, "deg": deg, "arcs": arcs,
    }


def build_observations(t):
    """登记一 tile 的全部观测（弧/交点/眼圈节点/卡扣区/边界穿越）。"""
    run, tile, bbox = t["run_id"], t["tile"], t["bbox"]
    obs = {"arcs": [], "junctions": [], "nodes": [], "zones": [], "bx": []}
    # 特殊点（度数!=2）先按 8 连通聚簇：分支像素簇只登记一个交点
    special = {(int(y), int(x)) for y, x in zip(*np.nonzero(t["skel"] > 0))
               if int(t["deg"][y, x]) != 2}
    pix_to_jid = {}
    seen = set()
    for sp in sorted(special):
        if sp in seen:
            continue
        stack, cluster = [sp], []
        seen.add(sp)
        while stack:
            q = stack.pop()
            cluster.append(q)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (q[0] + dy, q[1] + dx)
                    if nb in special and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        jid = "%s:%s:J%03d" % (run, tile, len(obs["junctions"]) + 1)
        cy = sum(p[0] for p in cluster) / len(cluster)
        cx = sum(p[1] for p in cluster) / len(cluster)
        for p in cluster:
            pix_to_jid[p] = jid
        obs["junctions"].append({
            "observation_id": jid, "kind": "arc_endpoint",
            "tile": tile, "run_id": run,
            "local_id": jid.rsplit(":", 1)[1],
            "px": [round(cx, 1), round(cy, 1)],
            "drawing": px_to_drawing(cx, cy, bbox),
            "degree": max(int(t["deg"][p]) for p in cluster),
            "n_pixels": len(cluster),
        })
    junc_seen = pix_to_jid
    for aid, a in sorted(t["arcs"].items()):
        pts_px = a["pixels"]
        pts = [px_to_drawing(x, y, bbox) for (y, x) in pts_px]
        ends = []
        for key in ("end_a", "end_b"):
            e = a[key]
            if e is None:
                ends.append(None)
                continue
            ends.append(junc_seen.get(e))
        obs["arcs"].append({
            "observation_id": "%s:%s:ARC%03d" % (run, tile, aid),
            "kind": "arc", "tile": tile, "run_id": run,
            "local_id": "ARC%03d" % aid, "arc_id": aid,
            "length_px": a["length"], "points_drawing": pts,
            "points_px": [[int(x), int(y)] for (y, x) in pts_px],
            "end_a_junction": ends[0], "end_b_junction": ends[1],
            "tangent_a_px": tangent_at(pts_px, True),
            "tangent_b_px": tangent_at(pts_px, False),
            "bbox_drawing": [min(p[0] for p in pts), min(p[1] for p in pts),
                             max(p[0] for p in pts), max(p[1] for p in pts)],
        })
    for n in t["json"]["clip_eyelet_nodes"]:
        obs["nodes"].append({
            "observation_id": "%s:%s:%s" % (run, tile, n["node_id"]),
            "kind": "eyelet_node", "tile": tile, "run_id": run,
            "local_id": n["node_id"], "zone_id": n["zone_id"],
            "drawing": [n["x"], n["y"]], "r_px": n["r_px"],
            "coverage": n["coverage"],
            "continuity_status": n.get("continuity_status"),
            "dist_to_skeleton_px": n.get("dist_to_skeleton_px"),
        })
    for c in t["json"]["channels"]:
        bx, by, bw, bh = c["bbox_px"]
        ctr = px_to_drawing(bx + bw / 2, by + bh / 2, bbox)
        obs["zones"].append({
            "observation_id": "%s:%s:%s" % (run, tile, c["zone_id"]),
            "kind": "clip_zone", "tile": tile, "run_id": run,
            "local_id": c["zone_id"], "drawing": ctr,
            "bbox_px": [bx, by, bw, bh], "status": c["status"],
            "n_path_stubs": len(c["path_stubs"]),
            "n_pairs_drawn": len(c["pairs_drawn"]),
        })
    for x in t["json"]["boundary_continuation"]["boundary_crossings"]:
        obs["bx"].append({
            "observation_id": "%s:%s:%s" % (run, tile, x["id"]),
            "kind": "boundary_crossing", "tile": tile, "run_id": run,
            "local_id": x["id"], "drawing": x["drawing"],
            "sides": x["sides"], "tangent_drawing": x["tangent_drawing"],
            "cluster_kind": x.get("cluster_kind"),
        })
    return obs


def dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


def arc_pair_evidence(a, b):
    """两弧观测的候选边证据（召回在外层做，这里算分项）。"""
    ends_a = [a["points_drawing"][0], a["points_drawing"][-1]]
    ends_b = [b["points_drawing"][0], b["points_drawing"][-1]]
    # 端点配对取较优朝向
    d_same = dist(ends_a[0], ends_b[0]) + dist(ends_a[1], ends_b[1])
    d_flip = dist(ends_a[0], ends_b[1]) + dist(ends_a[1], ends_b[0])
    flip = d_flip < d_same
    cm = curve_metrics(a["points_drawing"], b["points_drawing"])
    ta = [a["tangent_a_px"], a["tangent_b_px"]]
    tb = [b["tangent_b_px"], b["tangent_a_px"]] if flip else [
        b["tangent_a_px"], b["tangent_b_px"]]
    tang = [angle_deg(ta[0], tb[0]), angle_deg(ta[1], tb[1])]
    tang = [x for x in tang if x is not None]
    ev = {
        "endpoint_dist_sum_units": round(min(d_same, d_flip), 3),
        "flipped": flip, "curve": cm,
        "tangent_max_deg": round(max(tang), 1) if tang else None,
        "len_ratio": round(min(a["length_px"], b["length_px"])
                           / max(a["length_px"], b["length_px"]), 3),
    }
    fail = []
    if cm is None:
        fail.append("曲线采样为空")
    else:
        if cm["chamfer_px"] > config.STITCH_CURVE_CHAMFER_MAX_PX:
            fail.append("chamfer %.2f>%.1f" % (cm["chamfer_px"],
                                               config.STITCH_CURVE_CHAMFER_MAX_PX))
        if cm["hausdorff_px"] > config.STITCH_CURVE_HAUSDORFF_MAX_PX:
            fail.append("hausdorff %.2f>%.1f" % (cm["hausdorff_px"],
                                                 config.STITCH_CURVE_HAUSDORFF_MAX_PX))
        ovl = cm["overlap_frac"] * min(a["length_px"], b["length_px"])
        if ovl < config.STITCH_MIN_OVERLAP_LEN_PX:
            fail.append("重叠长度 %.0fpx<下限%d" % (ovl, config.STITCH_MIN_OVERLAP_LEN_PX))
    if ev["tangent_max_deg"] is not None and \
            ev["tangent_max_deg"] > config.STITCH_TANGENT_MAX_DEG:
        fail.append("切线差 %.1f>%.0f度" % (ev["tangent_max_deg"],
                                            config.STITCH_TANGENT_MAX_DEG))
    ev["compatible"] = not fail
    ev["fail_reasons"] = fail
    return ev


def junction_pair_evidence(a, b):
    """两交点（弧端点）观测的 compatible 证据（自家审查 R55 Y-2，
    2026-12-05）：交点是点、无曲线可比，compatible=距离
    <=STITCH_JUNCTION_TOL_UNITS 且度数一致性（度数相等或差
    <=STITCH_JUNCTION_DEGREE_DIFF_MAX）。召回在外层按距离做，
    本函数算分项并给 fail_reasons。"""
    d = dist(a["drawing"], b["drawing"])
    deg_diff = abs(a["degree"] - b["degree"])
    fail = []
    if d > config.STITCH_JUNCTION_TOL_UNITS:
        fail.append("距离 %.3f>%.1f单位" % (d, config.STITCH_JUNCTION_TOL_UNITS))
    if deg_diff > config.STITCH_JUNCTION_DEGREE_DIFF_MAX:
        fail.append("degree差%d>上限%d（%d vs %d）" % (
            deg_diff, config.STITCH_JUNCTION_DEGREE_DIFF_MAX,
            a["degree"], b["degree"]))
    return {"dist_units": round(d, 3),
            "degrees": [a["degree"], b["degree"]],
            "degree_diff": deg_diff,
            "compatible": not fail, "fail_reasons": fail}


def node_pair_evidence(a, b):
    """两眼圈节点观测的 compatible 证据（GPT R55 第二轮复核 P1-1）：
    召回（中心距离 <=STITCH_NODE_RECALL_TOL_UNITS）在外层做；
    compatible 须三项全过：中心距离 <=STITCH_NODE_COMPAT_DIST_MAX_UNITS、
    半径差 <=COMPARE_COMPAT_NODE_R_DIFF_MAX_PX、coverage 差
    <=COMPARE_COMPAT_NODE_COV_DIFF_MAX。逐项输出数值与阈值。"""
    d = dist(a["drawing"], b["drawing"])
    r_diff = abs(a["r_px"] - b["r_px"])
    cov_diff = abs(a["coverage"] - b["coverage"])
    fail = []
    if d > config.STITCH_NODE_COMPAT_DIST_MAX_UNITS:
        fail.append("中心距离 %.3f>%.1f单位" % (
            d, config.STITCH_NODE_COMPAT_DIST_MAX_UNITS))
    if r_diff > config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX:
        fail.append("半径差 %d>%dpx" % (
            r_diff, config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX))
    if cov_diff > config.COMPARE_COMPAT_NODE_COV_DIFF_MAX:
        fail.append("coverage差 %.3f>%.2f" % (
            cov_diff, config.COMPARE_COMPAT_NODE_COV_DIFF_MAX))
    return {"dist_units": round(d, 3),
            "dist_max_units": config.STITCH_NODE_COMPAT_DIST_MAX_UNITS,
            "r_diff_px": r_diff,
            "r_diff_max_px": config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX,
            "coverage_diff": round(cov_diff, 3),
            "coverage_diff_max": config.COMPARE_COMPAT_NODE_COV_DIFF_MAX,
            "compatible": not fail, "fail_reasons": fail}


def associate_bx(bx_list, arc_list):
    """BX 观测关联本 tile 局部弧端点（GPT R55 第二轮复核 P0-1）：
    每 BX 取同 tile 内弧端点（points_drawing 首/尾）距 BX 点最近
    且 <=STITCH_BX_ARC_ASSOC_TOL_UNITS 者。返回 {bx_obs_id: assoc}，
    assoc 含 arc 观测、end（"a"/"b"）、endpoint_to_bx_dist_units、
    arc_end_tangent_drawing；无关联记 arc=None 与原因。"""
    by_tile = {}
    for a in arc_list:
        by_tile.setdefault(a["tile"], []).append(a)
    out = {}
    for bx in bx_list:
        best = None
        for a in by_tile.get(bx["tile"], []):
            for end, p in (("a", a["points_drawing"][0]),
                           ("b", a["points_drawing"][-1])):
                d = dist(bx["drawing"], p)
                if d <= config.STITCH_BX_ARC_ASSOC_TOL_UNITS and \
                        (best is None or d < best[2]):
                    tang = a["tangent_a_px"] if end == "a" \
                        else a["tangent_b_px"]
                    best = (a, end, d, px_tangent_to_drawing(tang))
        if best is None:
            out[bx["observation_id"]] = {
                "arc": None, "end": None, "endpoint_to_bx_dist_units": None,
                "arc_end_tangent_drawing": None,
                "reason": "同 tile 无弧端点在 %.1f 单位内" %
                          config.STITCH_BX_ARC_ASSOC_TOL_UNITS}
        else:
            out[bx["observation_id"]] = {
                "arc": best[0], "end": best[1],
                "endpoint_to_bx_dist_units": round(best[2], 3),
                "arc_end_tangent_drawing": best[3], "reason": None}
    return out


def _bx_candidate_status(cands):
    """同一 BX_A 的候选接续定状态：全部检查过的候选若唯一（按全局
    弧对去重后）→ probable；多个 → candidate（ambiguous，不强选）；
    检查不过 → rejected。confirmed 永不输出（无真值验收）。"""
    passed = [c for c in cands if not c["fail_reasons"]]
    pairs = {(c["global_arc_a"], c["global_arc_b"]) for c in passed}
    for c in cands:
        if c["fail_reasons"]:
            c["status"] = "rejected"
            c["status_reason"] = "; ".join(c["fail_reasons"])
        elif len(pairs) == 1:
            c["status"] = "probable"
            c["status_reason"] = "双方有效弧+距离/切线检查全过且唯一候选（未真值验收，不确认）"
        else:
            c["status"] = "candidate"
            c["status_reason"] = "存在 %d 个竞争候选全局弧对，保留 ambiguous 不强选" % len(pairs)


def _merge_continuation_edges(raw_edges):
    """接续边全局去重（自家审查 Y-1，2026-12-05）：按无序全局弧对
    合并各 BX_A 产出的边——同一弧对从两侧 BX 各生成的边只留一条，
    距离最小者为主边，其余并入 supporting；状态不一致（probable/
    candidate）取弱者并在 status_reason 注明，避免 arc_adj 出现
    平行双 link 与证据重复计数。"""
    strength = {"probable": 2, "candidate": 1}
    by_pair = {}
    for e in raw_edges:
        key = tuple(sorted([e["global_arc_a"], e["global_arc_b"]]))
        by_pair.setdefault(key, []).append(e)
    merged = []
    for key, es in by_pair.items():
        es.sort(key=lambda e: e["dist_units"])
        main = dict(es[0])
        supporting = list(main.get("supporting", []))
        for e in es[1:]:
            supporting.append(
                {"bx_a": e["bx_a"], "bx_b": e["bx_b"], "kind": e["kind"],
                 "dist_units": e["dist_units"]})
            supporting.extend(e.get("supporting", []))
        main["supporting"] = supporting
        weakest = min(es, key=lambda e: strength.get(e["status"], 0))
        if weakest["status"] != main["status"]:
            main["status"] = weakest["status"]
            main["status_reason"] = (
                main.get("status_reason", "")
                + "；同弧对两侧 BX 状态不一致（probable/candidate），"
                "取弱者 " + weakest["status"])
        merged.append(main)
    return merged


def bx_continuation_candidates(bx_list, arc_list, bx_assoc, arc_to_global,
                               tile_bboxes):
    """BX 跨块接续候选（GPT R55 第二轮复核 P0-1，三段式
    arc_A.end→BX_A→BX_B→arc_B.end）：

    对每个已关联局部弧端点的 BX_A，在其他 tile 找对侧：
    (i) coincident_bx：对侧 BX_B 距 BX_A <=STITCH_BX_MATCH_TOL_UNITS
        且 BX_B 已关联弧端点 arc_B；
    (ii) through_arc：对侧 tile 覆盖 BX_A 点，其弧 arc_B 折线穿过
        BX_A 点（投影距 <=STITCH_BX_ARC_ASSOC_TOL_UNITS），BX_B 为
        虚拟投影点，arc_B 附着点可为端点或弧内部。
    对侧弧与 arc_A 同一全局弧者属重复观测归并（duplicate_covered），
    不建接续边——重复归并与相邻段接续是两种关系，分开记录。
    配对双方都有有效全局弧才建 continuation edge；记录距离/切线/
    两侧弧端切线/端点到 BX 距离/来源/判定原因。返回
    (continuation_edges, bx_pair_records)；后者含全部配对记录
    （含 rejected/duplicate_covered/unmatched），供审计。"""
    tol = config.STITCH_BX_ARC_ASSOC_TOL_UNITS
    by_tile_arcs = {}
    for a in arc_list:
        by_tile_arcs.setdefault(a["tile"], []).append(a)
    bx_by_id = {b["observation_id"]: b for b in bx_list}
    raw_edges = []
    records = []
    for bx_a in bx_list:
        assoc_a = bx_assoc[bx_a["observation_id"]]
        rec = {"bx_a": bx_a["observation_id"], "tile_a": bx_a["tile"],
               "arc_a": assoc_a["arc"]["observation_id"]
               if assoc_a["arc"] else None,
               "arc_a_end": assoc_a["end"],
               "endpoint_a_to_bx_dist_units":
                   assoc_a["endpoint_to_bx_dist_units"],
               "candidates": []}
        records.append(rec)
        if assoc_a["arc"] is None:
            rec["outcome"] = "unmatched"
            rec["reason"] = assoc_a["reason"]
            continue
        ga = arc_to_global.get(assoc_a["arc"]["observation_id"])
        if ga is None:
            rec["outcome"] = "unmatched"
            rec["reason"] = "关联弧为短弧（未进全局弧），不建接续"
            continue
        cands = []
        # (i) 重合 BX
        for bx_b in bx_list:
            if bx_b["tile"] == bx_a["tile"]:
                continue
            d = dist(bx_a["drawing"], bx_b["drawing"])
            if d > config.STITCH_BX_MATCH_TOL_UNITS:
                continue
            assoc_b = bx_assoc[bx_b["observation_id"]]
            if assoc_b["arc"] is None:
                continue
            gb = arc_to_global.get(assoc_b["arc"]["observation_id"])
            if gb is None:
                continue
            if gb == ga:
                rec["candidates"].append({
                    "kind": "coincident_bx", "bx_b": bx_b["observation_id"],
                    "arc_b": assoc_b["arc"]["observation_id"],
                    "global_arc_b": gb, "dist_units": round(d, 3),
                    "outcome": "duplicate_covered",
                    "reason": "对侧弧与本侧弧同一全局弧（重复观测归并，非接续）"})
                continue
            tang_bx = angle_deg(bx_a["tangent_drawing"],
                                bx_b["tangent_drawing"])
            tang_arc = angle_deg(assoc_a["arc_end_tangent_drawing"],
                                 assoc_b["arc_end_tangent_drawing"])
            fail = []
            if tang_bx is None or tang_bx > config.STITCH_BX_TANGENT_MAX_DEG:
                fail.append("BX切线差 %s>%.0f度" % (
                    tang_bx, config.STITCH_BX_TANGENT_MAX_DEG))
            if tang_arc is None or tang_arc > config.STITCH_BX_TANGENT_MAX_DEG:
                fail.append("弧端切线差 %s>%.0f度" % (
                    tang_arc, config.STITCH_BX_TANGENT_MAX_DEG))
            cands.append({
                "kind": "coincident_bx", "bx_a": bx_a["observation_id"],
                "bx_b": bx_b["observation_id"],
                "arc_a": assoc_a["arc"]["observation_id"],
                "arc_b": assoc_b["arc"]["observation_id"],
                "global_arc_a": ga, "global_arc_b": gb,
                "attachment_a": {"end": assoc_a["end"]},
                "attachment_b": {"end": assoc_b["end"]},
                "dist_units": round(d, 3),
                "bx_tangent_diff_deg": round(tang_bx, 1)
                if tang_bx is not None else None,
                "arc_tangent_diff_deg": round(tang_arc, 1)
                if tang_arc is not None else None,
                "endpoint_a_to_bx_dist_units":
                    assoc_a["endpoint_to_bx_dist_units"],
                "endpoint_b_to_bx_dist_units":
                    assoc_b["endpoint_to_bx_dist_units"],
                "fail_reasons": fail})
        # (ii) 对侧弧穿过 BX_A 点
        for tile_b, arcs_b in by_tile_arcs.items():
            if tile_b == bx_a["tile"]:
                continue
            bb = tile_bboxes[tile_b]
            px, py = bx_a["drawing"]
            if not (bb[0] - tol <= px <= bb[2] + tol
                    and bb[1] - tol <= py <= bb[3] + tol):
                continue
            for arc_b in arcs_b:
                gb = arc_to_global.get(arc_b["observation_id"])
                if gb is None or gb == ga:
                    continue
                proj = project_point_to_polyline(
                    bx_a["drawing"], arc_b["points_drawing"])
                if proj is None or proj["dist_units"] > tol:
                    continue
                tang_bx = angle_deg(bx_a["tangent_drawing"],
                                    proj["tangent_drawing"])
                tang_arc = angle_deg(assoc_a["arc_end_tangent_drawing"],
                                     proj["tangent_drawing"])
                fail = []
                if tang_bx is None or \
                        tang_bx > config.STITCH_BX_TANGENT_MAX_DEG:
                    fail.append("BX切线差 %s>%.0f度" % (
                        tang_bx, config.STITCH_BX_TANGENT_MAX_DEG))
                if tang_arc is None or \
                        tang_arc > config.STITCH_BX_TANGENT_MAX_DEG:
                    fail.append("弧端切线差 %s>%.0f度" % (
                        tang_arc, config.STITCH_BX_TANGENT_MAX_DEG))
                nseg = len(arc_b["points_drawing"]) - 1
                if proj["segment_index"] == 0 and proj["t"] <= 0.5:
                    att_b = {"end": "a"}
                elif proj["segment_index"] == nseg - 1 and proj["t"] >= 0.5:
                    att_b = {"end": "b"}
                else:
                    att_b = {"end": "interior",
                             "arc_length_pos_px":
                                 round(proj["arc_length_pos_px"], 1),
                             "segment_index": proj["segment_index"]}
                cands.append({
                    "kind": "through_arc", "bx_a": bx_a["observation_id"],
                    "bx_b": None, "bx_b_virtual_point":
                        [round(v, 3) for v in proj["projection"]],
                    "arc_a": assoc_a["arc"]["observation_id"],
                    "arc_b": arc_b["observation_id"],
                    "global_arc_a": ga, "global_arc_b": gb,
                    "attachment_a": {"end": assoc_a["end"]},
                    "attachment_b": att_b,
                    "dist_units": round(proj["dist_units"], 3),
                    "bx_tangent_diff_deg": round(tang_bx, 1)
                    if tang_bx is not None else None,
                    "arc_tangent_diff_deg": round(tang_arc, 1)
                    if tang_arc is not None else None,
                    "endpoint_a_to_bx_dist_units":
                        assoc_a["endpoint_to_bx_dist_units"],
                    "endpoint_b_to_bx_dist_units": None,
                    "fail_reasons": fail})
        _bx_candidate_status(cands)
        rec["candidates"].extend(
            {k: v for k, v in c.items() if k != "fail_reasons"}
            for c in cands)
        rec["outcome"] = ("continuation" if any(
            c["status"] in ("probable", "candidate") for c in cands)
            else "unmatched")
        if rec["outcome"] == "unmatched" and not rec["candidates"]:
            rec["reason"] = "对侧无重合 BX 且无弧穿过该点"
        elif rec["outcome"] == "unmatched":
            rec["reason"] = "对侧均为重复观测（同一全局弧）或被拒，无接续边"
        # 同一全局弧对多候选去重：保留距离最小者为边，其余作支撑
        by_pair = {}
        for c in cands:
            if c["status"] == "rejected":
                continue
            key = tuple(sorted([c["global_arc_a"], c["global_arc_b"]]))
            by_pair.setdefault(key, []).append(c)
        for key, cs in by_pair.items():
            cs.sort(key=lambda c: c["dist_units"])
            main = dict(cs[0])
            main["supporting"] = [
                {"bx_a": c["bx_a"], "bx_b": c["bx_b"], "kind": c["kind"],
                 "dist_units": c["dist_units"]} for c in cs[1:]]
            raw_edges.append(main)
    # 全局去重：同一无序全局弧对只留一条边（自家审查 Y-1）
    edges = _merge_continuation_edges(raw_edges)
    # 接续边编号（内容规范序：全局弧对→BX_A）
    edges.sort(key=lambda e: (tuple(sorted([e["global_arc_a"],
                                             e["global_arc_b"]])),
                              e["bx_a"]))
    for i, e in enumerate(edges):
        e["continuation_id"] = "CE%03d" % (i + 1)
    return edges, records


def content_sort_key(item):
    """内容规范序（自家审查 R55 Y-1，2026-12-05）：整图坐标→tile→
    observation_id，与 compare_offset_pilot.candidate_groups 同
    口径（x、y、tile、obs_id），使成组结果与输入排列无关。
    点观测（节点/交点）用 drawing 点；弧观测用 bbox+排序后两端点
    （方向无关）+弧长；observation_id 只作最后 tiebreak。"""
    tile = item.get("tile", "")
    oid = item.get("observation_id", "")
    if "drawing" in item:
        x, y = item["drawing"]
        return (x, y, tile, oid)
    if "points_drawing" in item:
        pts = item["points_drawing"]
        ends = sorted([pts[0], pts[-1]])
        bb = item.get("bbox_drawing") or [
            min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts)]
        return (bb[0], bb[1], bb[2], bb[3],
                ends[0][0], ends[0][1], ends[1][0], ends[1][1],
                item.get("length_px", 0), tile, oid)
    return (tile, oid)


def constrained_groups(items, compat):
    """完全连接受约束成组：成组前按内容规范序排序（见
    content_sort_key），新成员须与组内全员 compatible 才入组；
    成组本体与 compare_offset_pilot 共用 grouping_utils（名称只
    在一处定义）。返回 (groups, conflict_pairs)，下标均为 items
    原下标；组序按规范序首成员、组内成员按规范序。items 为观测
    列表，compat(i,j)->bool。"""
    order = sorted(range(len(items)),
                   key=lambda i: content_sort_key(items[i]))
    groups, where = grouping_utils.complete_link_groups(order, compat)
    # 冲突对：compatible 却未同组（被第三者挡住），或同 tile 互斥
    conflicts = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if where[i] != where[j] and compat(i, j):
                conflicts.append((i, j))
    return groups, conflicts


def group_status(members, items, conflict_idx, competing):
    tiles = [items[i]["tile"] for i in members]
    if len(set(tiles)) != len(tiles):
        return "conflict", "同 tile 多观测同组（互斥违反）"
    if len(members) == 1:
        return "unmatched", "无跨块对应观测"
    if any(i in competing for i in members):
        return "ambiguous", "成员存在竞争候选（可与组外观测 compatible）"
    return "probable_match", "两两 compatible 且无竞争候选（未真值验收，不确认）"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tiles = [load_tile(tid, rel) for tid, rel in TILES]
    registry = {"generated_by": "stitch_pilot.py (R55 原型)",
                "tiles": [], "observations": []}
    all_obs = {"arcs": [], "junctions": [], "nodes": [], "zones": [], "bx": []}
    for t in tiles:
        registry["tiles"].append({
            "tile": t["tile"], "run_id": t["run_id"],
            "bbox_drawing": t["bbox"], "json_path": t["json_path"],
            "json_sha256": t["json_sha256"],
            "skeleton_path": t["skel_path"], "skeleton_sha256": t["skel_sha256"],
            "code_version": t["json"].get("code_version"),
        })
        o = build_observations(t)
        for k in all_obs:
            all_obs[k].extend(o[k])
            registry["observations"].extend(
                {kk: vv for kk, vv in x.items()
                 if kk not in ("points_drawing", "points_px")}
                for x in o[k])

    # ---- 节点（眼圈）候选边与成组 ----
    # 召回=中心距离 <=STITCH_NODE_RECALL_TOL_UNITS；compatible 须
    # 距离+半径差+coverage 差三项全过（node_pair_evidence，P1-1）。
    nodes = all_obs["nodes"]
    node_edges = []
    compat_n = {}
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if nodes[i]["tile"] == nodes[j]["tile"]:
                continue
            if dist(nodes[i]["drawing"], nodes[j]["drawing"]) \
                    > config.STITCH_NODE_RECALL_TOL_UNITS:
                continue
            ev = node_pair_evidence(nodes[i], nodes[j])
            compat_n[(i, j)] = ev["compatible"]
            node_edges.append({
                "a": nodes[i]["observation_id"], "b": nodes[j]["observation_id"],
                "evidence": ev, "compatible": ev["compatible"],
                "status": "candidate_match" if ev["compatible"] else "rejected",
            })
    ngroups, nconf = constrained_groups(
        nodes, lambda i, j: compat_n.get((min(i, j), max(i, j)), False))
    ncompeting = set()
    for i, j in nconf:
        ncompeting.add(i); ncompeting.add(j)
    global_nodes = []
    for gi, g in enumerate(ngroups):
        st, why = group_status(g, nodes, nconf, ncompeting)
        global_nodes.append({
            "global_node_id": "GN%03d" % (gi + 1), "kind": "eyelet_node",
            "source_observations": [nodes[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "drawing": nodes[g[0]]["drawing"],
        })

    # ---- 交点（弧端点）成组 ----
    # compatible=距离+度数一致性（junction_pair_evidence，Y-2）；
    # 候选边逐条输出证据（被 degree 拒的也留痕）。
    juncs = all_obs["junctions"]
    compat_j = {}
    junction_edges = []
    for i in range(len(juncs)):
        for j in range(i + 1, len(juncs)):
            if juncs[i]["tile"] == juncs[j]["tile"]:
                continue
            if dist(juncs[i]["drawing"], juncs[j]["drawing"]) \
                    <= config.STITCH_JUNCTION_TOL_UNITS:
                ev = junction_pair_evidence(juncs[i], juncs[j])
                compat_j[(i, j)] = ev["compatible"]
                junction_edges.append({
                    "a": juncs[i]["observation_id"],
                    "b": juncs[j]["observation_id"],
                    "evidence": ev,
                    "status": "candidate_match" if ev["compatible"]
                              else "rejected",
                })
    jgroups, jconf = constrained_groups(
        juncs, lambda i, j: compat_j.get((min(i, j), max(i, j)), False))
    jcompeting = set()
    for i, j in jconf:
        jcompeting.add(i); jcompeting.add(j)
    global_junctions = []
    junc_to_global = {}
    for gi, g in enumerate(jgroups):
        st, why = group_status(g, juncs, jconf, jcompeting)
        gid = "GJ%03d" % (gi + 1)
        for i in g:
            junc_to_global[juncs[i]["observation_id"]] = gid
        global_junctions.append({
            "global_junction_id": gid,
            "source_observations": [juncs[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "drawing": juncs[g[0]]["drawing"],
            "degrees": [juncs[i]["degree"] for i in g],
        })

    # ---- 弧候选边与成组 ----
    arcs = [a for a in all_obs["arcs"]
            if a["length_px"] >= config.STITCH_MIN_ARC_LEN_PX]
    short_arcs = [a for a in all_obs["arcs"]
                  if a["length_px"] < config.STITCH_MIN_ARC_LEN_PX]
    arc_edges = []
    compat_a = {}
    for i in range(len(arcs)):
        for j in range(i + 1, len(arcs)):
            if arcs[i]["tile"] == arcs[j]["tile"]:
                continue
            ba, bb = arcs[i]["bbox_drawing"], arcs[j]["bbox_drawing"]
            tol = config.STITCH_ARC_RECALL_TOL_UNITS
            if ba[2] < bb[0] - tol or bb[2] < ba[0] - tol or \
                    ba[3] < bb[1] - tol or bb[3] < ba[1] - tol:
                continue
            ev = arc_pair_evidence(arcs[i], arcs[j])
            if ev["endpoint_dist_sum_units"] > 2 * tol and not ev["compatible"]:
                continue
            compat_a[(i, j)] = ev["compatible"]
            arc_edges.append({
                "a": arcs[i]["observation_id"], "b": arcs[j]["observation_id"],
                "evidence": ev,
                "status": "candidate_match" if ev["compatible"] else "rejected",
            })
    agroups, aconf = constrained_groups(
        arcs, lambda i, j: compat_a.get((min(i, j), max(i, j)), False))
    acompeting = set()
    for i, j in aconf:
        acompeting.add(i); acompeting.add(j)
    global_arcs = []
    arc_to_global = {}
    for gi, g in enumerate(agroups):
        st, why = group_status(g, arcs, aconf, acompeting)
        gid = "GA%03d" % (gi + 1)
        rep = arcs[g[0]]
        for i in g:
            arc_to_global[arcs[i]["observation_id"]] = gid
        global_arcs.append({
            "global_arc_id": gid,
            "source_observations": [arcs[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "rep_observation": rep["observation_id"],
            "points_drawing": rep["points_drawing"],
            "length_px_rep": rep["length_px"],
            "end_a_global_junction": junc_to_global.get(rep["end_a_junction"]),
            "end_b_global_junction": junc_to_global.get(rep["end_b_junction"]),
        })

    # ---- 边界穿越点接续（GPT R55 第二轮复核 P0-1）----
    # BX 先关联本 tile 弧端点，再找对侧（重合 BX 或穿过该点的弧），
    # 双方都有有效全局弧才建 continuation edge；接续边进全局邻接
    # 影响路径遍历。重复弧归并与相邻段接续分开两种关系。
    bxs = all_obs["bx"]
    bx_assoc = associate_bx(bxs, all_obs["arcs"])
    tile_bboxes = {t["tile"]: t["bbox"] for t in tiles}
    continuation_edges, bx_records = bx_continuation_candidates(
        bxs, all_obs["arcs"], bx_assoc, arc_to_global, tile_bboxes)
    bx_edges = bx_records  # 兼容旧输出键名：BX 配对审计记录

    # ---- 全局图：交点-弧邻接、路径序列、终端、未接通 ----
    adj = {}
    for ga in global_arcs:
        for end in ("end_a_global_junction", "end_b_global_junction"):
            gj = ga[end]
            if gj:
                adj.setdefault(gj, []).append(ga["global_arc_id"])
    terminals = []
    for gj in global_junctions:
        deg = len(adj.get(gj["global_junction_id"], []))
        gj["global_degree"] = deg
        if deg == 1:
            terminals.append({"global_junction_id": gj["global_junction_id"],
                              "drawing": gj["drawing"],
                              "merge_status": gj["merge_status"],
                              "source_observations": gj["source_observations"]})
    # 路径序列：弧邻接图上的极大链（不算主干 R57）。弧间连接有
    # 两种：经度数 2 交点（同块内连续）与经 probable 接续边（跨块
    # 接续，P0-1）；candidate 接续边不进遍历（未确认不强连）。
    # 序列状态继承组成弧/交点/接续边状态（P1-4）：任一关键连接
    # 未确认，序列不得标 confirmed（本轮 confirmed 恒 0）。
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    gj_by_id = {g["global_junction_id"]: g for g in global_junctions}
    arc_adj = {g["global_arc_id"]: [] for g in global_arcs}

    def _link(x, y, via):
        arc_adj[x].append((y, via))
        arc_adj[y].append((x, via))

    for gj_id, lst in adj.items():
        if len(lst) == 2 and lst[0] != lst[1]:
            _link(lst[0], lst[1], {"kind": "junction", "id": gj_id})
    for ce in continuation_edges:
        if ce["status"] == "probable":
            _link(ce["global_arc_a"], ce["global_arc_b"],
                  {"kind": "continuation", "id": ce["continuation_id"]})

    def _seq_status(seq_arcs, conns):
        rank = {"confirmed_match": 3, "probable_match": 2,
                "confirmed": 3, "probable": 2}
        vals = [rank.get(ga_by_id[a]["merge_status"], 1) for a in seq_arcs]
        jids = set()
        for a in seq_arcs:
            for e in ("end_a_global_junction", "end_b_global_junction"):
                if ga_by_id[a][e]:
                    jids.add(ga_by_id[a][e])
        vals += [rank.get(gj_by_id[j]["merge_status"], 1) for j in jids]
        ce_by_id = {c["continuation_id"]: c for c in continuation_edges}
        vals += [rank.get(ce_by_id[c["id"]]["status"], 1)
                 for c in conns if c["kind"] == "continuation"]
        m = min(vals) if vals else 1
        return {3: "confirmed", 2: "probable", 1: "candidate"}[m], jids

    def _outer_junction(ga_id, via):
        """序列端弧的外侧交点：连接经交点时取另一端；经接续边时按
        附着端取对侧端，附着于弧内部则 None（证据链里另有记录）。"""
        ga = ga_by_id[ga_id]
        if via is None:
            return ga["end_a_global_junction"]
        if via["kind"] == "junction":
            return ga["end_b_global_junction"] \
                if ga["end_a_global_junction"] == via["id"] \
                else ga["end_a_global_junction"]
        ce = {c["continuation_id"]: c
              for c in continuation_edges}[via["id"]]
        att = ce["attachment_a"] if ce["global_arc_a"] == ga_id \
            else ce["attachment_b"]
        if att["end"] == "a":
            return ga["end_b_global_junction"]
        if att["end"] == "b":
            return ga["end_a_global_junction"]
        return None

    used_arcs = set()
    used_edges = set()
    sequences = []

    def _walk(start, first_nb, first_via):
        seq = [start]
        conns = []
        used_arcs.add(start)
        prev, cur, via = start, first_nb, first_via
        while True:
            key = tuple(sorted([prev, cur])) + (via["id"],)
            if key in used_edges or cur in used_arcs:
                break
            used_edges.add(key)
            seq.append(cur)
            conns.append({"between": [prev, cur], **via})
            used_arcs.add(cur)
            nxts = [(n, v) for n, v in arc_adj[cur] if n != prev
                    and tuple(sorted([cur, n])) + (v["id"],)
                    not in used_edges]
            if len(arc_adj[cur]) != 2 or len(nxts) != 1:
                break
            prev, cur, via = cur, nxts[0][0], nxts[0][1]
        return seq, conns

    def _emit(seq, conns, note=None):
        st, jids = _seq_status(seq, conns)
        ce_by_id = {c["continuation_id"]: c for c in continuation_edges}
        chain = [{"type": "arc", "id": a,
                  "status": ga_by_id[a]["merge_status"]} for a in seq]
        chain += [{"type": "junction", "id": j,
                   "status": gj_by_id[j]["merge_status"]}
                  for j in sorted(jids)]
        chain += [{"type": "continuation", "id": c["id"],
                   "status": ce_by_id[c["id"]]["status"]}
                  for c in conns if c["kind"] == "continuation"]
        rec = {"sequence_id": "SEQ%03d" % (len(sequences) + 1),
               "global_arc_ids": seq, "connections": conns,
               "from_junction": _outer_junction(
                   seq[0], conns[0] if conns else None),
               "to_junction": _outer_junction(
                   seq[-1], conns[-1] if conns else None),
               "n_arcs": len(seq), "sequence_status": st,
               "evidence_chain": chain}
        if note:
            rec["note"] = note
        sequences.append(rec)

    starts = [g["global_arc_id"] for g in global_arcs
              if len(arc_adj[g["global_arc_id"]]) != 2]
    for s in starts:
        if s in used_arcs:
            continue
        if not arc_adj[s]:
            used_arcs.add(s)
            _emit([s], [], note="环或孤立弧")
            continue
        for nb, via in arc_adj[s]:
            if tuple(sorted([s, nb])) + (via["id"],) in used_edges:
                continue
            seq, conns = _walk(s, nb, via)
            _emit(seq, conns)
    for ga in global_arcs:  # 纯环（邻接度全 2 的剩余连通分量）
        gid = ga["global_arc_id"]
        if gid in used_arcs:
            continue
        nb, via = arc_adj[gid][0]
        seq, conns = _walk(gid, nb, via)
        _emit(seq, conns, note="环")

    unconnected = []
    for ga in global_arcs:
        if ga["merge_status"] in ("conflict", "ambiguous"):
            unconnected.append({"kind": "global_arc", "id": ga["global_arc_id"],
                                "reason": ga["status_reason"],
                                "source_observations": ga["source_observations"]})
    for gj in global_junctions:
        if gj["merge_status"] in ("conflict", "ambiguous"):
            unconnected.append({"kind": "global_junction",
                                "id": gj["global_junction_id"],
                                "reason": gj["status_reason"],
                                "source_observations": gj["source_observations"]})
    for t in tiles:
        for c in t["json"]["channels"]:
            if c["status"].startswith("阻断"):
                unconnected.append({
                    "kind": "clip_zone_blocked",
                    "id": "%s:%s:%s" % (t["run_id"], t["tile"], c["zone_id"]),
                    "reason": c["status"]})
    for e in arc_edges:
        if e["status"] == "rejected":
            unconnected.append({"kind": "arc_candidate_rejected",
                                "id": e["a"] + " <-> " + e["b"],
                                "reason": "; ".join(e["evidence"]["fail_reasons"])})
    for ce in continuation_edges:
        if ce["status"] == "candidate":
            unconnected.append({"kind": "continuation_candidate",
                                "id": ce["continuation_id"],
                                "reason": ce["status_reason"],
                                "source_observations": [ce["arc_a"], ce["arc_b"]]})
    for r in bx_records:
        if r["outcome"] == "unmatched":
            unconnected.append({"kind": "bx_unmatched", "id": r["bx_a"],
                                "reason": r.get("reason") or "无对侧接续候选"})

    # 眼圈节点挂弧登记（R34 不切段）：节点中心到弧折线最近投影
    # （GPT R55 第二轮复核 P1-2），超 STITCH_NODE_ATTACH_MAX_UNITS
    # 记 unattached 不强挂；只建关联不切断原弧。
    node_attach = []
    for gn in global_nodes:
        p = gn["drawing"]
        best = None
        for ga in global_arcs:
            proj = project_point_to_polyline(p, ga["points_drawing"])
            if proj is None:
                continue
            if best is None or proj["dist_units"] < best[1]["dist_units"]:
                best = (ga["global_arc_id"], proj)
        if best is None:
            node_attach.append({"global_node_id": gn["global_node_id"],
                                "attach_status": "unattached",
                                "attached_global_arc": None,
                                "reason": "无全局弧可投影"})
            continue
        gid, proj = best
        attached = proj["dist_units"] <= config.STITCH_NODE_ATTACH_MAX_UNITS
        node_attach.append({
            "global_node_id": gn["global_node_id"],
            "attach_status": "attached" if attached else "unattached",
            "attached_global_arc": gid if attached else None,
            "nearest_global_arc": gid,
            "min_dist_units": round(proj["dist_units"], 3),
            "max_attach_units": config.STITCH_NODE_ATTACH_MAX_UNITS,
            "projection_point": [round(v, 3) for v in proj["projection"]],
            "arc_length_pos_px": round(proj["arc_length_pos_px"], 1),
            "segment_index": proj["segment_index"],
            "tangent_drawing": [round(v, 3)
                                for v in proj["tangent_drawing"]],
            "reason": None if attached else
            "最近投影距 %.3f>上限%.1f单位，不强挂" % (
                proj["dist_units"], config.STITCH_NODE_ATTACH_MAX_UNITS)})
    for na in node_attach:
        if na["attach_status"] == "unattached":
            unconnected.append({"kind": "node_unattached",
                                "id": na["global_node_id"],
                                "reason": na["reason"]})

    result = {
        "kind": "R55_stitch_pilot",
        "note": "拼接为派生层，原始观测不可变；probable 不自动转 confirmed；"
                "无真值验收前 confirmed=0；不算主干（R57）",
        "tiles": registry["tiles"],
        "counts": {
            "arc_observations": len(arcs), "short_arcs_excluded": len(short_arcs),
            "junction_observations": len(juncs),
            "node_observations": len(nodes), "zone_observations": len(all_obs["zones"]),
            "bx_observations": len(bxs),
            "global_arcs": len(global_arcs),
            "global_junctions": len(global_junctions),
            "global_nodes": len(global_nodes),
            "path_sequences": len(sequences), "terminals": len(terminals),
            "unconnected_items": len(unconnected),
            "junction_candidate_edges": len(junction_edges),
            "junction_edges_rejected": sum(
                1 for e in junction_edges if e["status"] == "rejected"),
            "bx_associated": sum(1 for v in bx_assoc.values()
                                 if v["arc"] is not None),
            "continuation_edges": len(continuation_edges),
            "continuation_probable": sum(
                1 for c in continuation_edges if c["status"] == "probable"),
            "continuation_candidate": sum(
                1 for c in continuation_edges if c["status"] == "candidate"),
            "nodes_attached": sum(1 for n in node_attach
                                  if n["attach_status"] == "attached"),
            "nodes_unattached": sum(1 for n in node_attach
                                    if n["attach_status"] == "unattached"),
            "sequence_status_counts": {
                s: sum(1 for x in sequences if x["sequence_status"] == s)
                for s in ("confirmed", "probable", "candidate")},
        },
        "candidate_edges": {"nodes": node_edges, "arcs": arc_edges,
                            "junctions": junction_edges, "bx": bx_edges},
        "bx_associations": {
            k: {"arc": v["arc"]["observation_id"] if v["arc"] else None,
                "end": v["end"],
                "endpoint_to_bx_dist_units":
                    v["endpoint_to_bx_dist_units"],
                "reason": v["reason"]} for k, v in bx_assoc.items()},
        "continuation_edges": continuation_edges,
        "global_nodes": global_nodes, "global_junctions": global_junctions,
        "global_arcs": global_arcs, "node_attach": node_attach,
        "path_sequences": sequences, "branch_terminals": terminals,
        "unconnected": unconnected,
        "status_counts": {
            "arcs": _count_status(global_arcs), "junctions": _count_status(global_junctions),
            "nodes": _count_status(global_nodes)},
    }
    (OUT / "observation_registry.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "stitch_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    draw_redraw(tiles, global_arcs, global_junctions, global_nodes,
                bxs, continuation_edges)
    print(json.dumps(result["counts"], ensure_ascii=False))
    print(json.dumps(result["status_counts"], ensure_ascii=False))


def _count_status(items):
    out = {}
    for x in items:
        out[x["merge_status"]] = out.get(x["merge_status"], 0) + 1
    return out


COLORS = {"confirmed_match": (0, 180, 0), "probable_match": (255, 120, 0),
          "ambiguous": (0, 200, 220), "conflict": (0, 0, 255),
          "unmatched": (150, 150, 150)}


def draw_redraw(tiles, global_arcs, global_junctions, global_nodes,
                bxs=(), continuation_edges=()):
    xs = [t["bbox"][0] for t in tiles] + [t["bbox"][2] for t in tiles]
    ys = [t["bbox"][1] for t in tiles] + [t["bbox"][3] for t in tiles]
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    W = int((x2 - x1) * PPU); H = int((y2 - y1) * PPU)
    canvas = np.full((H, W, 3), 255, np.uint8)
    # 底图：tileA full 图（灰）拼贴预览，仅作参照
    base = ROOT / "qa/tiles/T_r01_c02/T_r01_c02_full_8px.png"
    for t in tiles:
        b = t["bbox"]
        ox = int((b[0] - x1) * PPU); oy = int((y2 - b[3]) * PPU)
        cv2.rectangle(canvas, (ox, oy), (ox + int((b[2] - b[0]) * PPU),
                                         oy + int((b[3] - b[1]) * PPU)),
                      (220, 220, 220), 1)
        cv2.putText(canvas, t["tile"], (ox + 6, oy + 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (180, 180, 180), 1)

    def to_px(p):
        return (int((p[0] - x1) * PPU), int((y2 - p[1]) * PPU))

    for ga in global_arcs:
        col = COLORS[ga["merge_status"]]
        pts = np.array([to_px(p) for p in ga["points_drawing"]], np.int32)
        if len(pts) >= 2:
            cv2.polylines(canvas, [pts], False, col, 2)
    for gj in global_junctions:
        cv2.circle(canvas, to_px(gj["drawing"]), 6, COLORS[gj["merge_status"]], -1)
    for gn in global_nodes:
        cv2.circle(canvas, to_px(gn["drawing"]), 10, COLORS[gn["merge_status"]], 2)
    # BX 观测点（品红菱形）与接续边（品红连线+编号，P0-1）
    bx_by_id = {b["observation_id"]: b for b in bxs}
    for b in bxs:
        cx, cy = to_px(b["drawing"])
        cv2.drawMarker(canvas, (cx, cy), (255, 0, 255),
                       cv2.MARKER_DIAMOND, 12, 2)
    for ce in continuation_edges:
        pa = bx_by_id[ce["bx_a"]]["drawing"]
        pb = bx_by_id[ce["bx_b"]]["drawing"] if ce["bx_b"] \
            else ce["bx_b_virtual_point"]
        col = (255, 0, 255) if ce["status"] == "probable" else (200, 160, 200)
        cv2.line(canvas, to_px(pa), to_px(pb), col, 2)
        mx, my = to_px([(pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2])
        cv2.putText(canvas, ce["continuation_id"], (mx + 4, my - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 1)
    legend = [("confirmed", COLORS["confirmed_match"]),
              ("probable", COLORS["probable_match"]),
              ("ambiguous", COLORS["ambiguous"]),
              ("conflict", COLORS["conflict"]),
              ("unmatched", COLORS["unmatched"])]
    for i, (name, col) in enumerate(legend):
        y = 30 + i * 26
        cv2.line(canvas, (10, y), (50, y), col, 3)
        cv2.putText(canvas, name, (56, y + 5), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (0, 0, 0), 1)
    cv2.imwrite(str(OUT / "stitch_redraw.png"), canvas)
    # CZ07 区域放大裁图（眼圈节点整图坐标 26778.0, 547.9 ±60 单位，
    # 含 CE005(y534)/CE006(y594) 两接续点）
    cx, cy = to_px([26778.0, 547.9])
    r = int(60 * PPU)
    crop = canvas[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
    cv2.imwrite(str(OUT / "stitch_redraw_cz07_crop.png"), crop)


if __name__ == "__main__":
    main()
