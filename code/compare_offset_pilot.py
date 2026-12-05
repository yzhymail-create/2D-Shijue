# -*- coding: utf-8 -*-
"""R54 试点对位比较 v2：候选组输出（GPT R54 复审 P0-1/P0-2/P1-3）。

v1（compare_tileA_vs_offset.json，已标记过期）用最近邻贪心一对一
配对，一个 tileA 对象只保留最近的一个偏移观测，其余进 only_offset，
会丢更完整观测且把候选误表为身份。本版改为：
- 每个原始观测（节点/卡扣区）列出容差内全部候选（不同块之间），
  带评分分项（整图距离/尺寸差/状态一致性），容差外最近者给
  排除原因；不做不可逆一对一消费；
- 候选边连通成 global candidate 组（一个全局候选可含多观测），
  组状态分 probable_match/ambiguous/conflict/unmatched；
  无人工真值集，永不输出 confirmed_match；
- 骨架指标改名「交叠区骨架几何覆盖率（2px 容差）」，列交叠区
  定义、有效像素、分母与计算方向（P1-3），不称接续正确率；
- CZ07 专项：五份观测（tileA/T2_r02_c02/T2_r02_c03/T2_r03_c02/
  T2_r03_c03）统一 run_id/时间/代码版本/参数哈希对账，并按
  「发现更完整观测/局部两桩配对/跨块身份确认/全局通道接续」
  四层分别下结论（P0-1）。
输出 qa/tiles_offset/compare_tileA_vs_offset_v2.json。
只读比较，不改任何识别结果。
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np

import config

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


class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def candidate_groups(obs, tol, kind):
    """obs: [{obs_id,tile,x,y,...}]。不同块之间 dist<=tol 建候选边，
    连通成组；每观测输出候选表（分项+排除原因），组给最终状态。
    禁止最近邻贪心一对一：容差内候选全保留。"""
    n = len(obs)
    dsu = DSU(n)
    edges = []
    per_obs = []
    for i in range(n):
        cands, excluded = [], []
        for j in range(n):
            if i == j or obs[i]["tile"] == obs[j]["tile"]:
                continue
            dist = float(np.hypot(obs[i]["x"] - obs[j]["x"],
                                  obs[i]["y"] - obs[j]["y"]))
            comp = {"candidate": obs[j]["obs_id"],
                    "dist_units": round(dist, 3),
                    "dist_px": round(dist * PPU, 1)}
            if kind == "zone":
                comp["bbox_w_diff_px"] = abs(
                    obs[i]["bbox_px"][2] - obs[j]["bbox_px"][2])
                comp["bbox_h_diff_px"] = abs(
                    obs[i]["bbox_px"][3] - obs[j]["bbox_px"][3])
                comp["status_candidate"] = obs[j]["status"]
                comp["status_agree"] = (
                    obs[i]["status"].split("（")[0]
                    == obs[j]["status"].split("（")[0])
            else:
                comp["r_px_diff"] = abs(obs[i]["r_px"] - obs[j]["r_px"])
                comp["coverage_candidate"] = obs[j].get("coverage")
            if dist <= tol:
                cands.append(comp)
                if i < j:
                    edges.append({"a": obs[i]["obs_id"],
                                  "b": obs[j]["obs_id"],
                                  "dist_units": round(dist, 3)})
                    dsu.union(i, j)
            else:
                excluded.append((dist, comp))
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
            "candidates": sorted(cands, key=lambda c: c["dist_units"]),
            "nearest_excluded": nearest_ex,
            "n_excluded_beyond_tol": len(excluded),
        })
    groups = {}
    for i in range(n):
        groups.setdefault(dsu.find(i), []).append(i)
    out_groups = []
    for gi, (_, idxs) in enumerate(sorted(groups.items())):
        members = [obs[i]["obs_id"] for i in idxs]
        tiles = sorted({obs[i]["tile"] for i in idxs})
        n_anchor = sum(1 for i in idxs if obs[i]["tile"] == "tileA")
        if len(idxs) == 1:
            status, why = "unmatched", "无其他块观测在容差内"
        elif n_anchor > 1:
            status, why = ("ambiguous",
                           "同一候选组含 %d 个 tileA 观测" % n_anchor)
        elif kind == "zone" and len({
                obs[i]["status"].split("（")[0] for i in idxs}) > 1:
            status, why = ("conflict",
                           "组内区状态不一致：%s" % sorted({
                               obs[i]["status"] for i in idxs}))
        else:
            status, why = ("probable_match",
                           "多块观测几何相容；无真值集，不确认身份")
        out_groups.append({
            "global_candidate_id": "%s-G%02d" % (kind.upper(), gi + 1),
            "members": members, "tiles": tiles,
            "n_tileA_members": n_anchor,
            "final_status": status, "status_reason": why,
            "note": "候选组≠身份确认；confirmed_match 须真值验收",
        })
    return per_obs, edges, out_groups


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

    # ---- 骨架交叠区几何覆盖率（P1-3 改名+分母/方向）----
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
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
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

    # ---- 节点/区候选组（P0-2）----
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
                "bbox_px": z["bbox_px"], "status": z["status"],
                "run_id": d.get("run_id")})
        return out

    nobs = node_obs("tileA", tileA)
    zobs = zone_obs("tileA", tileA)
    for tid, (d, _) in results.items():
        nobs += node_obs(tid, d)
        zobs += zone_obs(tid, d)
    n_per, n_edges, n_groups = candidate_groups(nobs, NODE_TOL, "node")
    z_per, z_edges, z_groups = candidate_groups(zobs, ZONE_TOL, "zone")

    # ---- CZ07 五份观测对账（P0-1）----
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
    cz_group = next((g for g in z_groups
                     if "tileA/CZ07" in g["members"]), None)
    cz_node_group = next((g for g in n_groups
                          if any(m.endswith("/CLN07") or
                                 "T2_r03_c03/CLN01" == m
                                 for m in g["members"])
                          and "T2_r03_c03/CLN01" in g["members"]), None)
    cz07_evidence = {
        "observations": cz_obs,
        "zone_candidate_group": cz_group,
        "node_candidate_group": cz_node_group,
        "conclusions_4level": {
            "1_发现更完整观测": {
                "verdict": "成立",
                "basis": "4 个偏移块均检出完整区 148×96px"
                         "（tileA 仅 58×26px 残片）且同坐标眼圈"
                         "节点 (26778.0, 547.9)"},
            "2_局部两桩配对": {
                "verdict": "成立（仅 T2_r03_c03 单块内）",
                "basis": "CZ01-X01↔X02 配对已接续，local_pair_score"
                         "=1.0（局部几何分，见 P1-5 定义）；"
                         "T2_r02_c02/T2_r02_c03 第二桩为 pending "
                         "临界带未配对，T2_r03_c02 无桩未证"},
            "3_跨块身份确认": {
                "verdict": "未确认",
                "basis": "五份区观测已同入一个候选组，但组内状态"
                         "冲突（已接续/单侧阻断/无桩未证并存），"
                         "且无真值集与全局约束验证，状态=conflict"},
            "4_全局通道接续": {
                "verdict": "未完成",
                "basis": "无全局图构建；正式拓扑仍受 Q5~Q11 门控"},
        },
        "wording_correction": (
            "旧报告「CZ07 阻断解除」降级为：局部阻断在 "
            "T2_r03_c03 单块内解除（局部两桩配对成立）；全局层 "
            "tileA CZ07 仍记 conflict/待确认，不得表述为跨块"
            "身份已确认或全局接续完成（GPT R54 复审 P0-1）。"),
    }

    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(config.QA_DIR.parent)).decode().strip()
    except Exception:
        head = None
    out = {
        "schema_version": "compare_v2_candidate_groups",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "generator": "code/compare_offset_pilot.py",
        "generator_code_version": head,
        "supersedes": {
            "file": "qa/tiles_offset/compare_tileA_vs_offset.json",
            "reason": "v1 最近邻贪心一对一配对（GPT R54 复审 "
                      "P0-2），已标记过期，勿与本版混用"},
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
        "nodes": {
            "tolerance_units": NODE_TOL,
            "n_observations": len(nobs),
            "candidate_edges": n_edges,
            "per_observation_candidates": n_per,
            "global_candidate_groups": n_groups,
        },
        "zones": {
            "tolerance_units": ZONE_TOL,
            "n_observations": len(zobs),
            "candidate_edges": z_edges,
            "per_observation_candidates": z_per,
            "global_candidate_groups": z_groups,
        },
        "CZ07_evidence": cz07_evidence,
    }
    p = config.QA_DIR / "tiles_offset" / "compare_tileA_vs_offset_v2.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    # 旧版标记过期（保留数据，只加状态键，不静默混用）
    old_p = config.QA_DIR / "tiles_offset" / "compare_tileA_vs_offset.json"
    if old_p.exists():
        old = json.loads(old_p.read_text(encoding="utf-8"))
        old["_status"] = ("SUPERSEDED 2026-12-05：v1 贪心配对版，"
                          "已被 compare_tileA_vs_offset_v2.json 取代"
                          "（GPT R54 复审 P0-2），勿再引用其配对结论")
        old_p.write_text(json.dumps(old, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    print("skeleton", json.dumps(skeleton["directions"],
                                 ensure_ascii=False))
    print("node groups", len(n_groups), "zone groups", len(z_groups))
    print("CZ07 zone group", cz_group)
    print("CZ07 node group", cz_node_group)
    print("->", p)


if __name__ == "__main__":
    main()
