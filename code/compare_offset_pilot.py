# -*- coding: utf-8 -*-
"""R54 试点对位比较 v3：受约束候选组（GPT 候选组传递性复审整改）。

v2（compare_tileA_vs_offset_v2.json，本版起标记过期）用 DSU 连通
分量成组：边可达即同组，存在 A-B、B-C 可连但 A-C 不可连的链式
传递误合并；同块互斥只查 tileA；评分分项不参与准入；区状态按
展示文案前缀比较；膨胀核 (5,5) 写死与配置容差脱钩。本版整改：
- P0-1 受约束成组：candidate_edge（中心距离宽松召回）与
  compatible_edge（可归并）分开；组扩张用完全连接约束——新成员
  须与组内所有成员两两相容才入组，不满足记 conflict relation；
  输出组内最大/最小两两距离与约束检查结果。
- P0-2 任意 tile 同块互斥：每组统计每 tile 成员数，任一 tile
  >1 记 conflict，禁 probable_match；去掉 tileA 特殊化。
- P0-3 评分分项参与 compatible 准入：节点半径差/coverage 差、
  区 bbox 尺寸差、区结构化状态（continuation_state/stub_count）；
  曲线级双向距离未实现，输出标注「未用于决策」。
- P1-5 区状态结构化：continuation_state/stub_count/
  pending_reason/connectivity_evidence 由运行数据字段推导，
  冲突判断按结构化字段，不再用文案前缀。
- P1-6 膨胀核由 config.COMPARE_SKEL_TOL_PX 推导（边长=2*容差+1），
  测试见 test_compare_groups.py。
- P1-7 历史字段口径：偏移块运行 JSON 的 pairs_drawn 字段名为
  score（无 local_pair_score），本版结论按 2026-12-03 定义的
  local_pair_score 公式回溯解释并注明。
2026-12-05 GPT 完整方案复审 P0-3：成组顺序由 obs_id 字典序
改内容规范序（x、y、tile、obs_id），分组与输入排列/obs_id
命名无关；反序复跑不一致的组标 ambiguous_partition。
输出 qa/tiles_offset/compare_tileA_vs_offset_v3.json；
v2 标记 SUPERSEDED。只读比较，不改任何识别结果。
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# 路径引导（GPT 完整方案复审 P1-5：清除开发机绝对路径，Windows 可运行）：
# 本地依赖目录由环境变量 HARNESS_LOCAL_LIBS 指定，缺省为项目上级 .pylibs；
# 目录不存在时不硬插（Windows 干净环境按 requirements.txt pip 安装即可）。
_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import cv2
import numpy as np

import config
import grouping_utils

PPU = config.PX_PER_UNIT
NODE_TOL = config.COMPARE_NODE_TOL_UNITS
ZONE_TOL = config.COMPARE_ZONE_TOL_UNITS


def latest_json(work):
    fs = sorted((config.QA_DIR / work).glob("channel_fix_*.json"))
    return json.loads(fs[-1].read_text(encoding="utf-8")), fs[-1].name


def run_meta(d, fname):
    p = d.get("provenance", {})
    return {
        "run_id": d.get("run_id"), "json": fname,
        "code_version": d.get("code_version"),
        "started_at": p.get("started_at"),
        "finished_at": p.get("finished_at"),
        "config_snapshot_sha256": p.get("config_snapshot_sha256"),
        "config_py_sha256": p.get("config_py_sha256"),
        "input_geom_sha256": p.get("input_geom_sha256"),
        "command": p.get("command"),
    }


def skel_canvas(d, work, canvas):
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


def skel_tol_kernel(tol_px):
    """由容差半径推导椭圆膨胀核：边长=2*容差+1（P1-6）。

    容差 2px → 5x5 核，水平/垂直方向覆盖半径恰为 2px，
    对角方向因椭圆核切角略小于 2px；JSON 声明的 tolerance_px
    与本核同源（config.COMPARE_SKEL_TOL_PX），禁止另行写死。
    """
    k = 2 * int(tol_px) + 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))


def zone_status_structured(z):
    """区状态结构化（P1-5）：由运行数据字段推导，不用文案前缀。

    continuation_state: reconnected（有 pairs_drawn）/ uncut
    （状态文案以「未切断」开头，路径经眼圈环在区外连通）/
    blocked（其余，含单侧桩/无桩未证/配对未达标）。
    pending_reason: blocked 时按桩数推导代码；pending 条目原始
    原因另存 pending_reasons_raw 供展示。
    """
    pairs = z.get("pairs_drawn") or []
    stubs = z.get("path_stubs") or []
    pend = z.get("pending") or []
    if pairs:
        state, evid = "reconnected", "pairs_drawn:%d" % len(pairs)
    elif (z.get("status") or "").startswith("未切断"):
        state, evid = "uncut", "ring_skeleton_outside_zone"
    else:
        state, evid = "blocked", "none"
    if state != "blocked":
        reason = None
    elif len(stubs) == 0:
        reason = "no_path_stub_connectivity_unproven"
    elif len(stubs) == 1:
        reason = "single_side_stub"
    else:
        reason = "pairing_below_threshold"
    return {
        "continuation_state": state,
        "stub_count": len(stubs),
        "pending_stub_count": len(z.get("pending_stubs") or []),
        "pending_reason": reason,
        "pending_reasons_raw": sorted(
            {p.get("reason", "") for p in pend if p.get("reason")}),
        "connectivity_evidence": evid,
        "status_text": z.get("status"),
    }


def pair_components(a, b, kind):
    """两观测的评分分项与 compatible 判定（P0-3）。

    candidate（宽松召回）由调用方按中心距离<=tol 决定；本函数
    只算分项并给出 compatible（可归并）与不通过原因。曲线级
    双向距离未实现，不在此处伪造字段。
    """
    dist = float(np.hypot(a["x"] - b["x"], a["y"] - b["y"]))
    comp = {"dist_units": round(dist, 3),
            "dist_px": round(dist * PPU, 1)}
    fail = []
    if kind == "zone":
        comp["bbox_w_diff_px"] = abs(a["bbox_px"][2] - b["bbox_px"][2])
        comp["bbox_h_diff_px"] = abs(a["bbox_px"][3] - b["bbox_px"][3])
        sa, sb = a["status_structured"], b["status_structured"]
        comp["continuation_state"] = [sa["continuation_state"],
                                      sb["continuation_state"]]
        comp["stub_count"] = [sa["stub_count"], sb["stub_count"]]
        if comp["bbox_w_diff_px"] > config.COMPARE_COMPAT_ZONE_W_DIFF_MAX_PX:
            fail.append("bbox宽差%dpx>上限%dpx" % (
                comp["bbox_w_diff_px"],
                config.COMPARE_COMPAT_ZONE_W_DIFF_MAX_PX))
        if comp["bbox_h_diff_px"] > config.COMPARE_COMPAT_ZONE_H_DIFF_MAX_PX:
            fail.append("bbox高差%dpx>上限%dpx" % (
                comp["bbox_h_diff_px"],
                config.COMPARE_COMPAT_ZONE_H_DIFF_MAX_PX))
        if sa["continuation_state"] != sb["continuation_state"]:
            fail.append("continuation_state不一致（%s vs %s）" % (
                sa["continuation_state"], sb["continuation_state"]))
        if sa["stub_count"] != sb["stub_count"]:
            fail.append("stub_count不一致（%d vs %d）" % (
                sa["stub_count"], sb["stub_count"]))
    else:
        comp["r_px_diff"] = abs(a["r_px"] - b["r_px"])
        ca, cb = a.get("coverage"), b.get("coverage")
        comp["coverage"] = [ca, cb]
        comp["coverage_diff"] = (None if ca is None or cb is None
                                 else round(abs(ca - cb), 3))
        if comp["r_px_diff"] > config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX:
            fail.append("半径差%dpx>上限%dpx" % (
                comp["r_px_diff"],
                config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX))
        if comp["coverage_diff"] is None:
            fail.append("coverage缺失，无法核对")
        elif comp["coverage_diff"] > config.COMPARE_COMPAT_NODE_COV_DIFF_MAX:
            fail.append("coverage差%.3f>上限%.2f" % (
                comp["coverage_diff"],
                config.COMPARE_COMPAT_NODE_COV_DIFF_MAX))
    comp["compatible"] = not fail
    comp["compatible_fail_reasons"] = fail
    return comp


def candidate_groups(obs, tol, kind):
    """受约束候选组（P0-1/P0-2/P0-3）。

    1) candidate_edge：不同 tile、中心距离<=tol（宽松召回）；
    2) compatible_edge：candidate 且分项约束全过（可归并）；
    3) 成组：按内容规范序（整图 x、y、tile、obs_id）逐个安置，
       新成员须与组内所有成员两两 compatible（完全连接约束）
       才入组，否则另起一组；candidate 但未同组的观测对记
       conflict_relations。规范序与输入顺序、obs_id 命名无关
       （GPT 完整方案复审 P0-3：旧版按 obs_id 字典序 first-fit，
       改名会翻转分组，探针实测 {A,B}|{C}→{C,B}|{A}）；
    4) ambiguity 检测：同一兼容图按规范序与反序各跑一遍
       first-fit，两划分不一致的组标 ambiguous_partition=True
       （划分不唯一，不静默选一组冒充确定）；输出采用规范序
       划分。检测是单向的：不一致必 ambiguous，一致不证明
       全局唯一（可能存在第三种划分），报告如实注明；
    5) 组状态：单成员 unmatched；任一 tile 成员数>1 → conflict
       （同块互斥，任意 tile 同规则）；组内两两相容 →
       probable_match（无真值集，永不 confirmed）。
    返回 (per_obs, candidate_edges, groups, conflict_relations)。
    """
    # 内容规范序：几何坐标优先，obs_id 只作最后 tiebreak，
    # 使分组结果与输入排列、obs_id 命名无关（P0-3）。
    obs = sorted(obs, key=lambda o: (o["x"], o["y"], o["tile"],
                                     o["obs_id"]))
    n = len(obs)
    pair = {}          # (i,j) i<j -> components（仅跨 tile）
    cand_adj = {i: set() for i in range(n)}
    compat_adj = {i: set() for i in range(n)}
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            if obs[i]["tile"] == obs[j]["tile"]:
                continue
            comp = pair_components(obs[i], obs[j], kind)
            pair[(i, j)] = comp
            if comp["dist_units"] <= tol:
                cand_adj[i].add(j); cand_adj[j].add(i)
                edges.append({
                    "a": obs[i]["obs_id"], "b": obs[j]["obs_id"],
                    "dist_units": comp["dist_units"],
                    "compatible": comp["compatible"],
                    "compatible_fail_reasons":
                        comp["compatible_fail_reasons"]})
                if comp["compatible"]:
                    compat_adj[i].add(j); compat_adj[j].add(i)

    def compatible(i, j):
        return j in compat_adj[i]

    # 完全连接约束成组（组内任意两成员必须 compatible）；成组
    # 本体抽到 grouping_utils 与 stitch_pilot 共用（名称只在一处
    # 定义，自家审查 R55 Y-1，2026-12-05）。
    def _first_fit(order):
        return grouping_utils.complete_link_groups(order, compatible)

    groups_idx, group_of = _first_fit(list(range(n)))
    # ambiguity 检测（P0-3）：反序 first-fit 划分与规范序不一致
    # 的组，说明存在同等合法的另一划分，标 ambiguous 不冒充确定。
    rev_groups, _ = _first_fit(list(reversed(range(n))))
    rev_sets = {frozenset(m) for m in rev_groups}
    ambiguous_gi = {gi for gi, m in enumerate(groups_idx)
                    if frozenset(m) not in rev_sets}

    # conflict relations：有 candidate 边但未同组
    conflicts = []
    for e in edges:
        ia = next(i for i in range(n) if obs[i]["obs_id"] == e["a"])
        ib = next(i for i in range(n) if obs[i]["obs_id"] == e["b"])
        if group_of[ia] == group_of[ib]:
            continue
        if e["compatible"]:
            # 两两相容但被组级约束挡住：找出组内不相容成员
            blockers = [obs[m]["obs_id"]
                        for m in groups_idx[group_of[ia]]
                        if not compatible(ib, m)]
            blockers += [obs[m]["obs_id"]
                         for m in groups_idx[group_of[ib]]
                         if not compatible(ia, m)]
            reason = ("两两相容但组级完全连接约束未满足"
                      "（与组内成员 %s 不相容），不归同组"
                      % "、".join(sorted(set(blockers))))
        else:
            reason = "候选边不满足可归并约束：" + "；".join(
                e["compatible_fail_reasons"])
        conflicts.append({"a": e["a"], "b": e["b"],
                          "dist_units": e["dist_units"],
                          "compatible": e["compatible"],
                          "reason": reason})

    per_obs = []
    for i in range(n):
        cands, excluded = [], []
        for j in range(n):
            if i == j or obs[i]["tile"] == obs[j]["tile"]:
                continue
            comp = pair[(min(i, j), max(i, j))]
            c = {"candidate": obs[j]["obs_id"]}
            c.update(comp)
            if comp["dist_units"] <= tol:
                cands.append(c)
            else:
                excluded.append((comp["dist_units"], c))
        excluded.sort(key=lambda e: e[0])
        nearest_ex = None
        if excluded:
            d0, c0 = excluded[0]
            nearest_ex = dict(c0)
            nearest_ex["exclusion_reason"] = (
                "整图距离 %.2f 单位 > 容差 %.1f 单位" % (d0, tol))
        per_obs.append({
            "obs_id": obs[i]["obs_id"], "tile": obs[i]["tile"],
            "drawing": [obs[i]["x"], obs[i]["y"]],
            "group": "%s-G%02d" % (kind.upper(), group_of[i] + 1),
            "candidates": sorted(cands, key=lambda c: c["dist_units"]),
            "nearest_excluded": nearest_ex,
            "n_excluded_beyond_tol": len(excluded),
        })

    out_groups = []
    for gi, idxs in enumerate(groups_idx):
        members = [obs[i]["obs_id"] for i in idxs]
        per_tile = {}
        for i in idxs:
            per_tile[obs[i]["tile"]] = per_tile.get(obs[i]["tile"], 0) + 1
        dists, violations = [], []
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                if obs[i]["tile"] == obs[j]["tile"]:
                    violations.append("%s 与 %s 同 tile" % (
                        obs[i]["obs_id"], obs[j]["obs_id"]))
                    continue
                comp = pair[(min(i, j), max(i, j))]
                dists.append(comp["dist_units"])
                if not comp["compatible"]:
                    violations.append("%s 与 %s 不相容：%s" % (
                        obs[i]["obs_id"], obs[j]["obs_id"],
                        "；".join(comp["compatible_fail_reasons"])))
        dup_tiles = {t: c for t, c in per_tile.items() if c > 1}
        if len(idxs) == 1:
            status = "unmatched"
            why = ("无两两相容的其他块观测" if cand_adj[idxs[0]]
                   else "无其他块观测在容差内")
            if cand_adj[idxs[0]]:
                why += "（有候选边但未满足可归并/组级约束，"
                why += "见 conflict_relations）"
        elif dup_tiles:
            status = "conflict"
            why = "同块互斥违反：%s" % dup_tiles
        elif violations:
            status = "conflict"
            why = "组内两两相容检查未过：%s" % violations
        else:
            status = "probable_match"
            why = "组内两两相容（距离+尺寸/状态约束全过）；无真值集，不确认身份"
        out_groups.append({
            "global_candidate_id": "%s-G%02d" % (kind.upper(), gi + 1),
            "members": members,
            "tiles": sorted(per_tile),
            "per_tile_member_counts": per_tile,
            "pairwise_dist_units": {
                "min": min(dists) if dists else None,
                "max": max(dists) if dists else None,
                "n_pairs": len(dists)},
            "constraint_check": {
                "pairwise_compatible_all": not violations,
                "violations": violations},
            "ambiguous_partition": gi in ambiguous_gi,
            "final_status": status, "status_reason": why,
            "note": "候选组≠身份确认；confirmed_match 须真值验收"
                    + ("；本组划分不唯一（反序成组结果不同，"
                       "ambiguous，见 P0-3）"
                       if gi in ambiguous_gi else ""),
        })
    return per_obs, edges, out_groups, conflicts


def main():
    tileA, nameA = latest_json("work_tileA")
    off = json.loads((config.QA_DIR / "tiles_offset" / "manifest.json")
                     .read_text(encoding="utf-8"))
    results = {}
    for t in off["tiles"]:
        results[t["tile_id"]] = latest_json("work_%s" % t["tile_id"])
    runs = {"tileA": run_meta(tileA, nameA)}
    for tid, (d, n) in results.items():
        runs[tid] = run_meta(d, n)
    cfg_hashes = {r["config_snapshot_sha256"] for r in runs.values()}
    code_versions = sorted({r["code_version"] for r in runs.values()})

    # ---- 骨架交叠区几何覆盖率（核由配置推导，P1-6）----
    boxes = [tileA["boundary_continuation"]["tile_bbox_drawing"]]
    for tid, (d, _) in results.items():
        boxes.append(d["boundary_continuation"]["tile_bbox_drawing"])
    ox = min(b[0] for b in boxes); oy = max(b[3] for b in boxes)
    W = int(round((max(b[2] for b in boxes) - ox) * PPU))
    H = int(round((oy - min(b[1] for b in boxes)) * PPU))
    canA = {"origin": (ox, oy), "img": np.zeros((H, W), bool)}
    canB = {"origin": (ox, oy), "img": np.zeros((H, W), bool)}
    rectA = skel_canvas(tileA, "work_tileA", canA)
    rectsB = {tid: skel_canvas(d, "work_%s" % tid, canB)
              for tid, (d, _) in results.items()}
    maskB = np.zeros((H, W), bool)
    for (x0, y0, x1, y1) in rectsB.values():
        maskB[y0:y1, x0:x1] = True
    x0, y0, x1, y1 = rectA
    inter = np.zeros((H, W), bool); inter[y0:y1, x0:x1] = True
    inter &= maskB
    A = canA["img"] & inter; B = canB["img"] & inter
    both = int((A & B).sum()); onlyA = int((A & ~B).sum())
    onlyB = int((B & ~A).sum())
    k = skel_tol_kernel(config.COMPARE_SKEL_TOL_PX)
    Ad = cv2.dilate(A.astype(np.uint8), k) > 0
    Bd = cv2.dilate(B.astype(np.uint8), k) > 0
    covB = float((B & Ad).sum()) / max(int(B.sum()), 1)
    covA = float((A & Bd).sum()) / max(int(A.sum()), 1)
    skeleton = {
        "metric_name_cn": "交叠区骨架几何覆盖率（2px 容差）",
        "metric_note": "像素邻近覆盖程度，不等于路径身份匹配率/"
                       "接续正确率（GPT R54 复审 P1-3）",
        "overlap_definition": "tileA 矩形 ∩ 9 个偏移块矩形并集，"
                              "整图坐标画布 8px/单位",
        "overlap_area_px": int(inter.sum()),
        "tolerance_px": config.COMPARE_SKEL_TOL_PX,
        "kernel": {"shape_px": list(k.shape),
                   "derived_from": "边长=2*tolerance_px+1，椭圆核；"
                                   "水平/垂直覆盖半径=tolerance_px，"
                                   "对角因切角略小（P1-6）"},
        "both_px": both, "only_tileA_px": onlyA, "only_offset_px": onlyB,
        "tileA_total_in_overlap_px": int(A.sum()),
        "offset_total_in_overlap_px": int(B.sum()),
        "directions": {
            "offset_covered_by_tileA": {
                "value": round(covB, 4),
                "numerator_px": int((B & Ad).sum()),
                "denominator_px": int(B.sum()),
                "denominator_def": "偏移骨架在交叠区内的像素数"},
            "tileA_covered_by_offset": {
                "value": round(covA, 4),
                "numerator_px": int((A & Bd).sum()),
                "denominator_px": int(A.sum()),
                "denominator_def": "tileA 骨架在交叠区内的像素数"},
        },
    }

    # ---- 节点/区受约束候选组（P0-1/P0-2/P0-3/P1-5）----
    def node_obs(tile, d):
        return [{"obs_id": "%s/%s" % (tile, n["node_id"]),
                 "tile": tile,
                 "x": n["entity_center"]["x"],
                 "y": n["entity_center"]["y"],
                 "r_px": n["entity_center"]["r_px"],
                 "coverage": n.get("coverage"),
                 "zone_id": n.get("zone_id"),
                 "run_id": d.get("run_id")}
                for n in d["clip_eyelet_nodes"]]

    def zone_obs(tile, d):
        bc = d["boundary_continuation"]
        bx1, by1, bx2, by2 = bc["tile_bbox_drawing"]
        out = []
        for z in d["channels"]:
            x, y, w, h = z["bbox_px"]
            out.append({
                "obs_id": "%s/%s" % (tile, z["zone_id"]),
                "tile": tile, "zone_id": z["zone_id"],
                "x": round(bx1 + (x + w / 2) / PPU, 3),
                "y": round(by2 - (y + h / 2) / PPU, 3),
                "bbox_px": z["bbox_px"],
                "status_structured": zone_status_structured(z),
                "run_id": d.get("run_id")})
        return out

    nobs = node_obs("tileA", tileA)
    zobs = zone_obs("tileA", tileA)
    for tid, (d, _) in results.items():
        nobs += node_obs(tid, d)
        zobs += zone_obs(tid, d)
    n_per, n_edges, n_groups, n_conf = candidate_groups(
        nobs, NODE_TOL, "node")
    z_per, z_edges, z_groups, z_conf = candidate_groups(
        zobs, ZONE_TOL, "zone")

    decision_fields = {
        "candidate_edge_used": ["整图中心距离<=容差"],
        "compatible_edge_used_node": [
            "半径差<=%dpx" % config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX,
            "coverage差<=%.2f" % config.COMPARE_COMPAT_NODE_COV_DIFF_MAX],
        "compatible_edge_used_zone": [
            "bbox宽差<=%dpx" % config.COMPARE_COMPAT_ZONE_W_DIFF_MAX_PX,
            "bbox高差<=%dpx" % config.COMPARE_COMPAT_ZONE_H_DIFF_MAX_PX,
            "continuation_state相等", "stub_count相等"],
        "not_used_in_decision": [
            "曲线级双向距离（未实现，仅供人工复核）",
            "切线方向/邻接关系（未实现）",
            "pending_reason/connectivity_evidence（已结构化记录，"
            "本版不作准入条件）"],
    }

    # ---- CZ07 五份观测对账（P0-1 证据链 + P1-7 字段口径）----
    cz_specs = [("tileA", tileA, "CZ07"),
                ("T2_r02_c02", results["T2_r02_c02"][0], "CZ07"),
                ("T2_r02_c03", results["T2_r02_c03"][0], "CZ09"),
                ("T2_r03_c02", results["T2_r03_c02"][0], "CZ01"),
                ("T2_r03_c03", results["T2_r03_c03"][0], "CZ01")]
    cz_obs = []
    for tile, d, zid in cz_specs:
        z = next(z for z in d["channels"] if z["zone_id"] == zid)
        bc = d["boundary_continuation"]
        bx1, by1, bx2, by2 = bc["tile_bbox_drawing"]
        x, y, w, h = z["bbox_px"]
        node = next((n for n in d["clip_eyelet_nodes"]
                     if n.get("zone_id") == zid), None)
        cz_obs.append({
            "tile": tile, "zone_id": zid,
            "obs_id": "%s/%s" % (tile, zid),
            "run_id": d.get("run_id"),
            "code_version": d.get("code_version"),
            "started_at": d.get("provenance", {}).get("started_at"),
            "finished_at": d.get("provenance", {}).get("finished_at"),
            "config_snapshot_sha256":
                d.get("provenance", {}).get("config_snapshot_sha256"),
            "tile_bbox_drawing": bc["tile_bbox_drawing"],
            "zone_bbox_px": z["bbox_px"],
            "zone_center_drawing": [
                round(bx1 + (x + w / 2) / PPU, 3),
                round(by2 - (y + h / 2) / PPU, 3)],
            "zone_size_px": [w, h],
            "status": z["status"],
            "status_structured": zone_status_structured(z),
            "path_stubs": z["path_stubs"],
            "pending_stubs": z["pending_stubs"],
            "pending": z["pending"],
            "pairs_drawn": z["pairs_drawn"],
            "eyelet_node": ({"node_id": node["node_id"],
                             "entity_center": node["entity_center"],
                             "coverage": node.get("coverage")}
                            if node else None),
            "entry_exit_path_drawing": [
                e.get("drawing") or [e["x"], e["y"]]
                for e in z["inventory_entry_exit"]
                if e.get("class") == "path"],
            "window_before": z.get("window_before"),
            "window_after": z.get("window_after"),
        })
    cz_ids = {o["obs_id"] for o in cz_obs}
    cz_groups = [g for g in z_groups if cz_ids & set(g["members"])]
    cz_conf = [c for c in z_conf if c["a"] in cz_ids or c["b"] in cz_ids]
    cz_node_group = next((g for g in n_groups
                          if "T2_r03_c03/CLN01" in g["members"]), None)
    cz07_evidence = {
        "observations": cz_obs,
        "zone_candidate_groups": cz_groups,
        "zone_conflict_relations": cz_conf,
        "node_candidate_group": cz_node_group,
        "score_field_note": (
            "P1-7：五份历史运行 JSON 的 pairs_drawn 字段名为 score"
            "（T2_r03_c03 CZ01 的 score=1.0），产物本身无 "
            "local_pair_score 字段；本版按 2026-12-03 定义的 "
            "local_pair_score 公式（0.5 角度项+0.5 垂距项，"
            "阈值 30°/24px）回溯解释该数值，属局部两桩几何分，"
            "非跨块身份置信度。"),
        "conclusions_4level": {
            "1_发现更完整观测": {
                "verdict": "成立",
                "basis": "4 个偏移块均检出完整区 148×96px"
                         "（tileA 仅 58×26px 残片）且同坐标眼圈"
                         "节点 (26778.0, 547.9)"},
            "2_局部两桩配对": {
                "verdict": "成立（仅 T2_r03_c03 单块内）",
                "basis": "CZ01-X01↔X02 配对已接续，历史字段 score"
                         "=1.0（按 local_pair_score 公式回溯解释，"
                         "见 score_field_note）；T2_r02_c02/"
                         "T2_r02_c03 第二桩为 pending 临界带未"
                         "配对，T2_r03_c02 无桩未证"},
            "3_跨块身份确认": {
                "verdict": "未确认",
                "basis": "受约束成组后五份区观测分入 %d 个候选组"
                         "（尺寸/状态/桩数约束不全过），组间记 "
                         "conflict_relations；无真值集与全局约束"
                         "验证，不确认同一实体" % len(cz_groups)},
            "4_全局通道接续": {
                "verdict": "未完成",
                "basis": "无全局图构建；正式拓扑仍受 Q5~Q11 门控"},
        },
        "wording_correction": (
            "旧报告「CZ07 阻断解除」降级为：局部阻断在 "
            "T2_r03_c03 单块内解除（局部两桩配对成立）；全局层 "
            "tileA CZ07 仍记待确认，不得表述为跨块身份已确认"
            "或全局接续完成（GPT R54 复审 P0-1）。"),
        "evidence_figure": "qa/tiles_offset/cz07_5obs_evidence.png"
                           "（P1-4，code/cz07_evidence_fig.py 生成）",
    }

    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(config.QA_DIR.parent)).decode().strip()
    except Exception:
        head = None
    out = {
        "schema_version": "compare_v3_constrained_groups",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "generator": "code/compare_offset_pilot.py",
        "generator_code_version": head,
        "supersedes": {
            "file": "qa/tiles_offset/compare_tileA_vs_offset_v2.json",
            "reason": "v2 用 DSU 连通分量成组（传递误合并风险）、"
                      "同块互斥只查 tileA、分项不参与准入、状态按"
                      "文案前缀比较、膨胀核写死（GPT 候选组传递性"
                      "复审 P0-1/P0-2/P0-3/P1-5/P1-6），已标记过期，"
                      "勿与本版混用"},
        "runs": runs,
        "run_consistency": {
            "same_config_snapshot_sha256": len(cfg_hashes) == 1,
            "config_snapshot_sha256_set": sorted(cfg_hashes),
            "code_versions": code_versions,
            "note": "tileA 运行（23:37）与偏移块运行（23:59~00:00）"
                    "代码版本不同、参数快照哈希相同；识别参数"
                    "零改动，差异仅为两次运行间提交。",
        },
        "skeleton_overlap": skeleton,
        "decision_fields": decision_fields,
        "nodes": {
            "tolerance_units": NODE_TOL,
            "n_observations": len(nobs),
            "candidate_edges": n_edges,
            "per_observation_candidates": n_per,
            "global_candidate_groups": n_groups,
            "conflict_relations": n_conf,
        },
        "zones": {
            "tolerance_units": ZONE_TOL,
            "n_observations": len(zobs),
            "candidate_edges": z_edges,
            "per_observation_candidates": z_per,
            "global_candidate_groups": z_groups,
            "conflict_relations": z_conf,
        },
        "CZ07_evidence": cz07_evidence,
    }
    p = config.QA_DIR / "tiles_offset" / "compare_tileA_vs_offset_v3.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    # 旧版标记过期（保留数据，只加状态键，不静默混用）
    for old_name, note in (
            ("compare_tileA_vs_offset.json",
             "SUPERSEDED 2026-12-05：v1 贪心配对版，已被 "
             "compare_tileA_vs_offset_v3.json 取代，勿再引用其配对结论"),
            ("compare_tileA_vs_offset_v2.json",
             "SUPERSEDED 2026-12-05：v2 DSU 连通分量版（传递误合并"
             "风险，GPT 候选组传递性复审 P0-1），已被 "
             "compare_tileA_vs_offset_v3.json 取代，勿再引用其成组结论")):
        old_p = config.QA_DIR / "tiles_offset" / old_name
        if old_p.exists():
            old = json.loads(old_p.read_text(encoding="utf-8"))
            old["_status"] = note
            old_p.write_text(json.dumps(old, ensure_ascii=False,
                                        indent=1), encoding="utf-8")
    print("skeleton", json.dumps(skeleton["directions"],
                                 ensure_ascii=False))
    print("node groups", len(n_groups), "zone groups", len(z_groups))
    print("node conflicts", len(n_conf), "zone conflicts", len(z_conf))
    print("CZ07 zone groups", [g["global_candidate_id"]
                               for g in cz_groups])
    print("CZ07 node group", cz_node_group)
    print("->", p)


if __name__ == "__main__":
    main()
