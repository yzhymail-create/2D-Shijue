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
    nodes = all_obs["nodes"]
    node_edges = []
    compat_n = {}
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if nodes[i]["tile"] == nodes[j]["tile"]:
                continue
            d = dist(nodes[i]["drawing"], nodes[j]["drawing"])
            if d > config.STITCH_NODE_RECALL_TOL_UNITS:
                continue
            r_diff = abs(nodes[i]["r_px"] - nodes[j]["r_px"])
            cov_diff = abs(nodes[i]["coverage"] - nodes[j]["coverage"])
            ok = (r_diff <= config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX
                  and cov_diff <= config.COMPARE_COMPAT_NODE_COV_DIFF_MAX)
            compat_n[(i, j)] = ok
            node_edges.append({
                "a": nodes[i]["observation_id"], "b": nodes[j]["observation_id"],
                "dist_units": round(d, 3), "r_diff_px": r_diff,
                "coverage_diff": round(cov_diff, 3), "compatible": ok,
                "status": "candidate_match" if ok else "rejected",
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

    # ---- 边界穿越点配对（跨块接续证据）----
    bxs = all_obs["bx"]
    bx_edges = []
    for i in range(len(bxs)):
        for j in range(i + 1, len(bxs)):
            if bxs[i]["tile"] == bxs[j]["tile"]:
                continue
            d = dist(bxs[i]["drawing"], bxs[j]["drawing"])
            if d > config.STITCH_BX_MATCH_TOL_UNITS:
                continue
            ang = angle_deg(bxs[i]["tangent_drawing"], bxs[j]["tangent_drawing"])
            ok = ang is not None and ang <= config.STITCH_BX_TANGENT_MAX_DEG
            bx_edges.append({
                "a": bxs[i]["observation_id"], "b": bxs[j]["observation_id"],
                "dist_units": round(d, 3), "tangent_diff_deg": ang,
                "compatible": ok,
                "status": "candidate_match" if ok else "rejected",
            })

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
    # 路径序列：从终端/分支交点出发的极大链（不算主干 R57）
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    gj_deg = {g["global_junction_id"]: g["global_degree"]
              for g in global_junctions}

    def other_end(ga, gj):
        if ga["end_a_global_junction"] == gj:
            return ga["end_b_global_junction"]
        if ga["end_b_global_junction"] == gj:
            return ga["end_a_global_junction"]
        return None

    used = set()
    sequences = []
    starts = [g["global_junction_id"] for g in global_junctions
              if g["global_degree"] != 2]
    for s in starts:
        for first in adj.get(s, []):
            if first in used:
                continue
            seq, cur_gj, cur_arc = [first], s, first
            used.add(first)
            while True:
                nxt_gj = other_end(ga_by_id[cur_arc], cur_gj)
                if nxt_gj is None or gj_deg.get(nxt_gj, 0) != 2:
                    break
                nxt = [x for x in adj.get(nxt_gj, []) if x != cur_arc]
                if not nxt or nxt[0] in used:
                    break
                seq.append(nxt[0]); used.add(nxt[0])
                cur_gj, cur_arc = nxt_gj, nxt[0]
            sequences.append({"sequence_id": "SEQ%03d" % (len(sequences) + 1),
                              "global_arc_ids": seq,
                              "from_junction": s, "to_junction": cur_gj
                              if other_end(ga_by_id[cur_arc], cur_gj) is None
                              else other_end(ga_by_id[cur_arc], cur_gj),
                              "n_arcs": len(seq)})
    for ga in global_arcs:  # 纯环/孤立弧
        if ga["global_arc_id"] not in used:
            sequences.append({"sequence_id": "SEQ%03d" % (len(sequences) + 1),
                              "global_arc_ids": [ga["global_arc_id"]],
                              "from_junction": ga["end_a_global_junction"],
                              "to_junction": ga["end_b_global_junction"],
                              "n_arcs": 1, "note": "环或孤立弧"})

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

    # 眼圈节点挂弧登记（R34 不切段）
    node_attach = []
    for gn in global_nodes:
        p = gn["drawing"]
        best = None
        for ga in global_arcs:
            for q in ga["points_drawing"]:
                d = dist(p, q)
                if best is None or d < best[1]:
                    best = (ga["global_arc_id"], d)
        node_attach.append({"global_node_id": gn["global_node_id"],
                            "nearest_global_arc": best[0] if best else None,
                            "dist_units": round(best[1], 3) if best else None})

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
        },
        "candidate_edges": {"nodes": node_edges, "arcs": arc_edges,
                            "junctions": junction_edges, "bx": bx_edges},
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
    draw_redraw(tiles, global_arcs, global_junctions, global_nodes)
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


def draw_redraw(tiles, global_arcs, global_junctions, global_nodes):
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


if __name__ == "__main__":
    main()
