# -*- coding: utf-8 -*-
"""Muse 执行 65 块逐块对照验收（2026-12-13 纠正版任务书）。

只读分析，不改生产代码、不改 JSON、不跑 Kaggle、不改人工真值。
输入：本地 qa/tile_audit_20261213/（原图/叠加图/audit.json）+
      qa/tiles/<tile>/params.json + ocr_merged.json +
      qa/stitch_pilot/observation_registry.json + qa/tiles/manifest.json +
      code/truth_T_r03_c04.json（仅 T_r03_c04）+
      qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json（冻结指标）。

量测（阈值见报告，均为量测口径、不是验收门槛）：
  ink        原图灰度 < 200 的像素（线/字/框/表全部墨迹）。
  skel       骨架 PNG 白像素（黑底白骨架；自动判向）。
  skel_on_ink  骨架像素中距最近墨迹 <= 2px 的比例（骨架是否落在真线上）。
  ink_explained 墨迹像素中距骨架 <= 3px 的比例（扣除 OCR 框与 tables_masked 后
               再算 unexplained；unexplained 连通域 >= 300px 且最长边 >= 50px
               列为疑似漏线候选）。
  seg_on_skel  正式段 path_px 采样点距骨架的平均距离；> 3px 记异常段。
  node_on_ink  节点 px 距最近墨迹 > 5px 记异常节点；段端点距最近节点 > 5px 记异常端点；
               节点 degree 与实际关联段数不符记度数不符。
  boundary     边界穿越：按生产口径（code/check_boundary_alignment.py）——
               把穿越点图纸坐标换算到每个包含该点的相邻块像素坐标，
               量到该块骨架的距离；> 5px 记边界断线（gap）。登记表
               跨块配对是错的：同一穿越点在多块边界上重复登记、且
               相对块的对边相距 60 单位重叠带，点对点配对恒不匹配。
               本轮 162 个穿越全部用此法重测。
  ocr          OCR 框中心距最近正式段（无正式段时距骨架）> 60px 记孤儿标签；
               仅作量测指标，不计入结论（表/注释文字本就远离路径）。
  missed_wire  疑似漏线候选再分 wire-like：PCA 主轴长度 >= 150px 且
               次轴宽度 <= 60px，再加骨架单曲线检验（skimage 细化后
               端点恰为 2、分支点为 0、骨架长 >= 100px）；表行/文字行/
               影线条虽细长但骨架多分支，一律排除。再分类（第 3 节后）：
               中心距正式段 <= 5px 的是骨架漏段（拓扑里有线，只是骨架
               断了），不算遗漏；1–2px 横线落在 tables_masked 的 y 带
               内且 x 与掩膜相邻的是表横线（掩膜缺口/外沿），不算遗漏。
               只剩单曲线才判线状遗漏。
  pilot        T_r03_c04：独立重算真值节点→机器节点位置配对（160px 容差
               = 20 图纸单位；冻结 12 对实测距离 15.9–153.9px，160px 为
               盖住冻结 spread 的最小整容差；y 翻错时距离 460–2091px，
               故映射本身已验证）；只比对冻结的 12 个可比标签，其余
               真值节点配对另列。

逐块结论：遗漏（有 wire-like 漏线候选）/ 错误（段/节点/端点/边界
量测超差）/ 无法判断（空拓扑且有墨迹无骨架，无法区分原图无路径
与管线未提取）/ 正确（定义见报告）。
用法：PYTHONPATH=.pylibs python3.12 code/muse_tile_audit_20261213.py
输出：qa/muse_tile_audit_20261213/results.json、crops/（最严重 10 处放大裁切）。
"""
import json
import os
import sys
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import cv2
import numpy as np
from skimage.morphology import skeletonize

ROOT = _PROJECT_ROOT
PKG = ROOT / "qa" / "tile_audit_20261213"
OUTDIR = ROOT / "qa" / "muse_tile_audit_20261213"
OUTDIR.mkdir(parents=True, exist_ok=True)

INK_T = 200          # 原图墨迹阈值（灰度 < 200）
SKEL_ON_INK_TOL = 2.0   # 骨架落在墨迹上的容差 px
INK_NEAR_SKEL_TOL = 3.0  # 墨迹被骨架解释的容差 px
NODE_ON_INK_TOL = 5.0
SEG_ON_SKEL_TOL = 3.0
ENDPOINT_NODE_TOL = 5.0
BOUNDARY_MATCH_TOL = 20.0  # 图纸单位
OCR_ORPHAN_TOL = 60.0
MISSED_MIN_AREA = 300
MISSED_MIN_SIDE = 50
PILOT_MATCH_TOL = 160.0  # px（= 20 图纸单位；冻结 12 对实测 15.9–153.9px）
BLANK_INK_MAX = 5000   # 墨迹少于此数视为空白块
BOUNDARY_GAP_TOL_PX = 5.0  # 相邻块骨架对位容差（同 config.BOUNDARY_ALIGN_TOL_PX）
WIRE_PC_LEN_MIN = 150.0  # wire-like：PCA 主轴长度下限 px
WIRE_PC_WID_MAX = 60.0   # wire-like：PCA 次轴宽度上限 px
BORDER_EXIT_PX = 8.0     # 段端点距图块边缘 <= 此值视为边界出口，不与节点比对
BLANK_SKEL_MAX = 1000


def load_gray(path):
    im = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if im is None:
        raise FileNotFoundError(str(path))
    return im


def skeleton_mask(im):
    """白像素 < 5% 视为黑底白骨架；否则视为白底黑骨架。"""
    white = int((im > 200).sum())
    total = im.size
    if white < 0.05 * total:
        return im > 200, "white_on_black"
    return im < 128, "black_on_white"


def dist_to(mask):
    """到最近 True 像素的欧氏距离；mask 全 False 时返回全 inf。"""
    if not mask.any():
        return np.full(mask.shape, np.inf, dtype=np.float32)
    inv = (~mask).astype(np.uint8)
    return cv2.distanceTransform(inv, cv2.DIST_L2, 3)


_SKEL_DIST_CACHE = OrderedDict()
_SKEL_DIST_CACHE_MAX = 12


def get_skel_dist(tile):
    """某块骨架的距离变换（LRU 缓存，避免 65 块反复加载）。"""
    if tile in _SKEL_DIST_CACHE:
        _SKEL_DIST_CACHE.move_to_end(tile)
        return _SKEL_DIST_CACHE[tile]
    audit = json.loads((PKG / tile / f"{tile}_audit.json").read_text())
    skel_path = audit["sources"]["skeleton"]
    skel_im = load_gray(ROOT / skel_path if not os.path.isabs(skel_path) else skel_path)
    skel, _mode = skeleton_mask(skel_im)
    d = dist_to(skel)
    _SKEL_DIST_CACHE[tile] = d
    while len(_SKEL_DIST_CACHE) > _SKEL_DIST_CACHE_MAX:
        _SKEL_DIST_CACHE.popitem(last=False)
    return d


def polyline_points(path_px):
    return np.array(path_px, dtype=np.float32)


def main():
    t0 = datetime.now()
    manifest = json.loads((ROOT / "qa" / "tiles" / "manifest.json").read_text())
    tiles = [t["tile_id"] for t in manifest["tiles"]]
    tile_bbox = {t["tile_id"]: t["bbox_drawing"] for t in manifest["tiles"]}
    neighbors = {t["tile_id"]: t["neighbors"] for t in manifest["tiles"]}

    reg = json.loads((ROOT / "qa" / "stitch_pilot" / "observation_registry.json").read_text())
    obs_by_tile = defaultdict(list)
    for ob in reg["observations"]:
        obs_by_tile[ob["tile"]].append(ob)

    results = {}
    totals = Counter()
    run_log = {"started_at": t0.isoformat(), "python": sys.version.split()[0],
               "cv2": cv2.__version__, "tiles": len(tiles), "failures": []}

    for tile in tiles:
        r = {"tile": tile}
        try:
            r.update(audit_tile(tile, tile_bbox[tile], neighbors[tile],
                                obs_by_tile.get(tile, []), tile_bbox))
        except Exception as e:  # noqa: BLE001 - 单块失败记下来继续跑
            r["status"] = "未跑成"
            r["error"] = f"{type(e).__name__}: {e}"
            run_log["failures"].append(tile)
        results[tile] = r
        for k in ("nodes", "segments", "arcs", "arc_endpoints", "eyelets",
                  "boundary_crossings", "clip_zones", "ocr_entries"):
            totals[k] += r.get("counts", {}).get(k, 0) or 0

    # T_r03_c04 试点独立重数
    pilot = pilot_recount()
    results["T_r03_c04"]["pilot_recount"] = pilot

    # 最严重 10 处：按 wire-like 漏线面积 + 异常段/节点/边界断线数排序
    ranked = sorted(
        (v for v in results.values() if isinstance(v, dict) and v.get("status") != "未跑成"),
        key=lambda v: (v.get("missed_wire_like_area", 0)
                       + 2000 * len(v.get("bad_segments", []))
                       + 2000 * len(v.get("bad_nodes", []))
                       + 2000 * len(v.get("boundary_gaps", []))),
        reverse=True)
    worst10 = [v["tile"] for v in ranked[:10]]
    crops = make_crops(worst10, results)

    out = {"generated_by": "code/muse_tile_audit_20261213.py",
           "generated_at": datetime.now().isoformat(),
           "run_seconds": (datetime.now() - t0).total_seconds(),
           "run_log": run_log,
           "thresholds": {
               "ink_gray_lt": INK_T, "skel_on_ink_tol_px": SKEL_ON_INK_TOL,
               "ink_near_skel_tol_px": INK_NEAR_SKEL_TOL,
               "node_on_ink_tol_px": NODE_ON_INK_TOL,
               "seg_on_skel_mean_tol_px": SEG_ON_SKEL_TOL,
               "endpoint_node_tol_px": ENDPOINT_NODE_TOL,
               "boundary_gap_tol_px": BOUNDARY_GAP_TOL_PX,
               "wire_pc_len_min_px": WIRE_PC_LEN_MIN,
               "wire_pc_wid_max_px": WIRE_PC_WID_MAX,
               "wire_cover_seg_tol_px": 5.0,
               "table_rule_y_margin_px": 8,
               "table_rule_x_gap_px": 64,
               "border_exit_px": BORDER_EXIT_PX,
               "ocr_orphan_tol_px": OCR_ORPHAN_TOL,
               "missed_min_area_px": MISSED_MIN_AREA,
               "missed_min_side_px": MISSED_MIN_SIDE,
               "pilot_match_tol_px": PILOT_MATCH_TOL,
               "blank_ink_max_px": BLANK_INK_MAX},
           "totals_recounted": dict(totals),
           "worst10": worst10,
           "crops": crops,
           "tiles": results}
    (OUTDIR / "results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"tiles={len(tiles)} failures={run_log['failures']}")
    print("verdicts:", Counter(v.get("verdict", "?") for v in results.values()))
    print("totals:", dict(totals))
    print("worst10:", worst10)
    print("wrote", OUTDIR / "results.json")
    return 0


def audit_tile(tile, bbox, nbrs, obs, all_bbox):
    r = {}
    audit = json.loads((PKG / tile / f"{tile}_audit.json").read_text())
    params = json.loads((ROOT / "qa" / "tiles" / tile / "params.json").read_text())
    orig = load_gray(ROOT / "qa" / "tiles" / tile / f"{tile}_full_8px.png")
    skel_path = audit["sources"]["skeleton"]
    skel_im = load_gray(ROOT / skel_path if not os.path.isabs(skel_path) else skel_path)
    skel, skel_mode = skeleton_mask(skel_im)
    ink = orig < INK_T

    counts = audit["counts"]
    ft = params.get("formal_topology", {}) or {}
    nodes = ft.get("nodes", []) or []
    segs = ft.get("segments", []) or []
    r["counts"] = {
        "nodes": len(nodes), "segments": len(segs),
        "arcs": counts.get("arcs", 0), "arc_endpoints": counts.get("arc_endpoints", 0),
        "eyelets": counts.get("eyelet_nodes", 0),
        "boundary_crossings": counts.get("boundary_crossings", 0),
        "clip_zones": counts.get("clip_zones", 0),
        "ocr_entries": counts.get("ocr_entries", 0)}
    # 与 audit.json 计数核对（params/登记源重数）
    reg_counts = Counter(o["kind"] for o in obs)
    r["count_check"] = {
        "audit_vs_params_nodes": counts.get("nodes_formal") == len(nodes),
        "audit_vs_params_segments": counts.get("segments_formal") == len(segs),
        "audit_vs_registry_arcs": counts.get("arcs") == reg_counts["arc"],
        "audit_vs_registry_endpoints": counts.get("arc_endpoints") == reg_counts["arc_endpoint"],
        "audit_vs_registry_eyelets": counts.get("eyelet_nodes") == reg_counts["eyelet_node"],
        "audit_vs_registry_crossings": counts.get("boundary_crossings") == reg_counts["boundary_crossing"],
        "audit_vs_registry_clipzones": counts.get("clip_zones") == reg_counts["clip_zone"],
    }
    r["formal_topology_empty"] = (len(nodes) == 0 and len(segs) == 0)
    r["ink_px"] = int(ink.sum())
    r["skel_px"] = int(skel.sum())
    r["skel_mode"] = skel_mode

    d_ink = dist_to(ink)
    d_skel = dist_to(skel)
    # 1. 骨架是否落在真线上
    if r["skel_px"]:
        r["skel_on_ink_frac"] = float((d_ink[skel] <= SKEL_ON_INK_TOL).mean())
    else:
        r["skel_on_ink_frac"] = None
    # 2. 墨迹被骨架解释的比例（先扣 OCR 框与表框）
    excl = np.zeros(ink.shape, dtype=bool)
    ocr_path = ROOT / "qa" / "tiles" / tile / "ocr_merged.json"
    ocr = None
    if ocr_path.exists():
        ocr = json.loads(ocr_path.read_text())
        for e in ocr:
            x1, y1, x2, y2 = [int(round(v)) for v in e["aabb"]]
            x1, y1 = max(0, x1 - 3), max(0, y1 - 3)
            x2, y2 = min(ink.shape[1], x2 + 3), min(ink.shape[0], y2 + 3)
            if x2 > x1 and y2 > y1:
                excl[y1:y2, x1:x2] = True
    for (x, y, w, h) in (params.get("tables_masked") or []):
        x1, y1 = max(0, int(x) - 5), max(0, int(y) - 5)
        x2, y2 = min(ink.shape[1], int(x + w) + 5), min(ink.shape[0], int(y + h) + 5)
        excl[y1:y2, x1:x2] = True
    ink_net = ink & (~excl)
    r["ink_net_px"] = int(ink_net.sum())
    if r["ink_net_px"]:
        r["ink_explained_frac"] = float((d_skel[ink_net] <= INK_NEAR_SKEL_TOL).mean())
    else:
        r["ink_explained_frac"] = None
    # 疑似漏线：未被骨架解释的墨迹连通域
    unexpl = ink_net & (d_skel > INK_NEAR_SKEL_TOL)
    r["unexplained_ink_px"] = int(unexpl.sum())
    n_cc, labels, stats, cents = cv2.connectedComponentsWithStats(
        unexpl.astype(np.uint8), connectivity=8)
    missed = []
    for i in range(1, n_cc):
        area = int(stats[i, cv2.CC_STAT_AREA])
        w, h = int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT])
        if area >= MISSED_MIN_AREA and max(w, h) >= MISSED_MIN_SIDE:
            cx, cy = float(cents[i][0]), float(cents[i][1])
            # wire-like 判定：PCA 主轴长、次轴窄的才像线；方框/表框主次轴都大。
            # 再加骨架单曲线检验：表行/文字行/影线条虽细长，骨架多分支，
            # 一律排除；只有细化后恰 2 端点、0 分支点、骨架长 >= 100px 的才算线。
            ys, xs = np.nonzero(labels == i)
            pts = np.stack([xs, ys], axis=1).astype(np.float64)
            pc_len, pc_wid, wire_like = None, None, False
            skel_len, skel_ep, skel_br = None, None, None
            if len(pts) >= 10:
                cov = np.cov((pts - pts.mean(axis=0)).T)
                eig = np.linalg.eigvalsh(cov)[::-1]
                eig = np.maximum(eig, 0.0)
                pc_len, pc_wid = 4.0 * float(np.sqrt(eig[0])), 4.0 * float(np.sqrt(eig[1]))
                if pc_len >= WIRE_PC_LEN_MIN and pc_wid <= WIRE_PC_WID_MAX:
                    x0, y0 = int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP])
                    sub = np.pad((labels[y0:y0 + h, x0:x0 + w] == i), 1)
                    sk = skeletonize(sub).astype(np.int32)
                    skel_len = int(sk.sum())
                    # 8 邻域计数（pad 后切片相加，无卷绕；须先转 int32，
                    # 布尔数组相加是逻辑或，会把所有邻居数都算成 1）
                    P = np.pad(sk, 1)
                    nb = (P[:-2, :-2] + P[:-2, 1:-1] + P[:-2, 2:]
                          + P[1:-1, :-2] + P[1:-1, 2:]
                          + P[2:, :-2] + P[2:, 1:-1] + P[2:, 2:])
                    skel_ep = int(((sk == 1) & (nb == 1)).sum())
                    skel_br = int(((sk == 1) & (nb >= 3)).sum())
                    wire_like = bool(skel_ep == 2 and skel_br == 0 and skel_len >= 100)
            missed.append({
                "area_px": area, "bbox_px": [int(stats[i, cv2.CC_STAT_LEFT]),
                                             int(stats[i, cv2.CC_STAT_TOP]), w, h],
                "center_px": [round(cx, 1), round(cy, 1)],
                "center_drawing": [round(bbox[0] + cx / 8.0, 1),
                                   round(bbox[1] + (ink.shape[0] - cy) / 8.0, 1)],
                "touches_border": bool(
                    stats[i, cv2.CC_STAT_LEFT] == 0
                    or stats[i, cv2.CC_STAT_TOP] == 0
                    or stats[i, cv2.CC_STAT_LEFT] + w >= ink.shape[1]
                    or stats[i, cv2.CC_STAT_TOP] + h >= ink.shape[0]),
                "pc_len_px": round(pc_len, 1) if pc_len is not None else None,
                "pc_wid_px": round(pc_wid, 1) if pc_wid is not None else None,
                "skel_len_px": skel_len,
                "skel_endpoints": skel_ep,
                "skel_branchpoints": skel_br,
                "wire_like": wire_like,
            })
    missed.sort(key=lambda m: -m["area_px"])
    r["missed_candidates"] = missed[:5]
    r["missed_total_area"] = int(sum(m["area_px"] for m in missed))
    r["missed_n"] = len(missed)
    # wire-like 初筛（第 3 节后按段覆盖/表横线再分类，此处先记初筛数）
    r["missed_wire_like_screened_n"] = sum(1 for m in missed if m["wire_like"])
    r["missed_wire_like_screened"] = [m for m in missed if m["wire_like"]][:5]

    # 3. 正式段：是否贴合骨架；端点是否落在节点上
    node_xy = {n["machine_id"]: np.array(n["px"], dtype=np.float32) for n in nodes}
    bad_segs, bad_endpoints = [], []
    border_exits = 0
    seg_pts_all = []
    for s in segs:
        pts = polyline_points(s.get("path_px") or [])
        if len(pts) == 0:
            bad_segs.append({"seg_id": s.get("seg_id"), "reason": "path_px 为空"})
            continue
        seg_pts_all.append(pts)
        xs = np.clip(pts[:, 0].astype(int), 0, ink.shape[1] - 1)
        ys = np.clip(pts[:, 1].astype(int), 0, ink.shape[0] - 1)
        d = d_skel[ys, xs]
        d = d[np.isfinite(d)]
        mean_d = float(d.mean()) if len(d) else float("inf")
        max_d = float(d.max()) if len(d) else float("inf")
        if mean_d > SEG_ON_SKEL_TOL:
            bad_segs.append({"seg_id": s.get("seg_id"), "mean_dist_to_skel_px": round(mean_d, 2),
                             "max_dist_px": round(max_d, 2),
                             "mid_px": [round(float(pts[len(pts) // 2][0]), 1),
                                        round(float(pts[len(pts) // 2][1]), 1)]})
        for end in (pts[0], pts[-1]):
            # 边界出口（端点贴着图块边缘）不是节点接头，不与节点比对
            if (end[0] <= BORDER_EXIT_PX or end[0] >= ink.shape[1] - 1 - BORDER_EXIT_PX
                    or end[1] <= BORDER_EXIT_PX or end[1] >= ink.shape[0] - 1 - BORDER_EXIT_PX):
                border_exits += 1
                continue
            if node_xy:
                best = min(float(np.linalg.norm(end - p)) for p in node_xy.values())
                if best > ENDPOINT_NODE_TOL:
                    bad_endpoints.append({"seg_id": s.get("seg_id"),
                                          "end_px": [round(float(end[0]), 1), round(float(end[1]), 1)],
                                          "nearest_node_dist_px": round(best, 1)})
    r["bad_segments"] = bad_segs
    r["bad_endpoints"] = bad_endpoints[:10]
    r["bad_endpoints_total"] = len(bad_endpoints)  # 未截断总数（列表只存前 10）
    r["bad_segments_total"] = len(bad_segs)
    r["border_exits_n"] = border_exits

    # wire-like 候选再分类（只认“原图有线、骨架/段上都没有”的真遗漏）：
    # ①中心距正式段 <= 5px → 骨架漏段（拓扑里有线，只是骨架断了）；
    # ②1–2px 横线落在 tables_masked 的 y 带内且 x 与掩膜相邻
    #   → 表横线（掩膜缺口/外沿的表规则线）。
    seg_pts = (np.concatenate(seg_pts_all) if seg_pts_all
               else np.zeros((0, 2), dtype=np.float32))
    tables = params.get("tables_masked") or []
    kept, skel_gaps, table_rules = [], [], []
    for m in [x for x in missed if x["wire_like"]]:
        cx, cy = m["center_px"]
        covered = False
        if len(seg_pts):
            covered = bool(np.hypot(seg_pts[:, 0] - cx, seg_pts[:, 1] - cy).min() <= 5.0)
        if covered:
            m["reclass"] = "skeleton_gap"
            skel_gaps.append(m)
            continue
        x, y, w, h = m["bbox_px"]
        is_rule = False
        if h <= 2:
            for (tx, ty, tw, th) in tables:
                if ty - 8 <= cy <= ty + th + 8 and not (x + w < tx - 64 or x > tx + tw + 64):
                    is_rule = True
                    break
        if is_rule:
            m["reclass"] = "table_rule"
            table_rules.append(m)
            continue
        kept.append(m)
    r["missed_wire_like"] = kept
    r["missed_wire_like_n"] = len(kept)
    r["missed_wire_like_area"] = int(sum(m["area_px"] for m in kept))
    r["skeleton_gaps"] = skel_gaps
    r["table_rules"] = table_rules

    # 4. 节点：是否落在墨迹上；度数是否与关联段数一致
    bad_nodes, degree_mismatch = [], []
    incident = Counter()
    for s in segs:
        for nid in (s.get("end_nodes") or []):
            incident[nid] += 1
    for n in nodes:
        x, y = int(round(n["px"][0])), int(round(n["px"][1]))
        if 0 <= x < ink.shape[1] and 0 <= y < ink.shape[0]:
            dd = float(d_ink[y, x])
        else:
            dd = float("inf")
        if dd > NODE_ON_INK_TOL:
            bad_nodes.append({"machine_id": n["machine_id"], "px": [n["px"][0], n["px"][1]],
                              "dist_to_ink_px": round(dd, 1) if np.isfinite(dd) else None,
                              "drawing_xy": n.get("drawing_xy")})
        if n.get("degree") is not None and incident.get(n["machine_id"], 0) != n["degree"]:
            degree_mismatch.append({"machine_id": n["machine_id"],
                                    "degree_field": n["degree"],
                                    "incident_segments": incident.get(n["machine_id"], 0)})
    r["bad_nodes"] = bad_nodes
    r["bad_nodes_total"] = len(bad_nodes)
    r["degree_mismatch"] = degree_mismatch

    # 5. 边界穿越：生产口径（check_boundary_alignment.py）——穿越点图纸坐标
    #    换算到每个包含该点的相邻块像素坐标，量到该块骨架的距离；> 5px 记断线。
    #    不配对登记表：同一穿越点在多块边界上重复登记，且相对块对边相距
    #    60 单位重叠带，点对点配对恒不匹配（首版 162/162 未配对即由此造成）。
    crossings = [o for o in obs if o["kind"] == "boundary_crossing"]
    gaps, outer = [], []
    for c in crossings:
        dx, dy = c["drawing"]
        containing = [nb for nb, bb in all_bbox.items() if nb != tile
                      and bb[0] <= dx <= bb[2] and bb[1] <= dy <= bb[3]]
        if not containing:
            outer.append({"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                          "sides": c.get("sides")})
            continue
        best = None
        for nb in containing:
            bb = all_bbox[nb]
            d_nb = get_skel_dist(nb)
            H, W = d_nb.shape
            px = int(round((dx - bb[0]) * 8.0))
            py = int(round((bb[3] - dy) * 8.0))
            px = min(max(px, 0), W - 1)
            py = min(max(py, 0), H - 1)
            dist = float(d_nb[py, px])
            if best is None or dist < best[0]:
                best = (dist, nb)
        if best is not None and best[0] > BOUNDARY_GAP_TOL_PX:
            gaps.append({"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                         "sides": c.get("sides"), "nearest_skel_dist_px": round(best[0], 1),
                         "checked_tile": best[1]})
    r["boundary_total"] = len(crossings)
    r["boundary_checked"] = len(crossings) - len(outer)
    r["boundary_outer"] = outer
    r["boundary_gaps"] = gaps
    r["boundary_gaps_total"] = len(gaps)
    r["unmatched_boundary"] = gaps  # 兼容旧字段名：现指断线 gap，不再是配对失败

    # 6. OCR：标签是否贴着路径
    if ocr is not None:
        ref = d_skel
        if seg_pts_all:
            seg_mask = np.zeros(ink.shape, dtype=bool)
            for pts in seg_pts_all:
                xs = np.clip(pts[:, 0].astype(int), 0, ink.shape[1] - 1)
                ys = np.clip(pts[:, 1].astype(int), 0, ink.shape[0] - 1)
                seg_mask[ys, xs] = True
            ref = dist_to(seg_mask)
        orphans = []
        dists = []
        for e in ocr:
            cx, cy = e.get("cx"), e.get("cy")
            if cx is None:
                x1, y1, x2, y2 = e["aabb"]
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            xi, yi = int(round(cx)), int(round(cy))
            if 0 <= xi < ink.shape[1] and 0 <= yi < ink.shape[0]:
                dd = float(ref[yi, xi])
            else:
                dd = float("inf")
            dists.append(dd)
            if dd > OCR_ORPHAN_TOL:
                orphans.append({"text": e.get("text"), "center_px": [round(cx, 1), round(cy, 1)],
                                "dist_px": round(dd, 1) if np.isfinite(dd) else None})
        dists = np.array([d for d in dists if np.isfinite(d)], dtype=float)
        r["ocr"] = {"n": len(ocr),
                    "median_dist_px": round(float(np.median(dists)), 1) if len(dists) else None,
                    "p90_dist_px": round(float(np.percentile(dists, 90)), 1) if len(dists) else None,
                    "orphans_n": len(orphans), "orphans": orphans[:10]}
    else:
        r["ocr"] = {"n": 0, "note": "无 OCR 数据（N/A）"}

    # 结论（口径见报告）：遗漏只认 wire-like 漏线候选；非线状未解释墨迹
    # （框/表/文字）只进筛查清单，不直接判遗漏。OCR 孤儿标签不计入结论
    # （表/注释文字本就远离路径）。空拓扑且有墨迹无骨架时拒判。
    if r["missed_wire_like_n"] > 0:
        verdict = "遗漏"
    elif bad_segs or bad_nodes or degree_mismatch or bad_endpoints or gaps:
        verdict = "错误"
    elif r["formal_topology_empty"]:
        if r["ink_px"] >= BLANK_INK_MAX and r["skel_px"] >= BLANK_SKEL_MAX:
            verdict = "错误"  # 骨架已提路径、正式拓扑为空：拓扑构建缺失
            r["empty_topology_note"] = "骨架有提取、正式拓扑为空"
        elif r["ink_px"] >= BLANK_INK_MAX:
            verdict = "无法判断"
            r["empty_topology_note"] = "原图有墨迹但骨架/拓扑均无提取，证据不足拒判"
        else:
            verdict = "正确"
            r["empty_topology_note"] = "空白块：原图基本无墨迹"
    else:
        verdict = "正确"
        if r["missed_n"] > 0:
            r["note"] = "有未解释墨迹，但无 wire-like 候选（筛查清单见 missed_candidates）"
    r["verdict"] = verdict
    r["status"] = "done"
    return r


_OBS_CACHE = {}


def obs_by_tile_global(tile):
    if "all" not in _OBS_CACHE:
        reg = json.loads((ROOT / "qa" / "stitch_pilot" / "observation_registry.json").read_text())
        d = defaultdict(list)
        for ob in reg["observations"]:
            d[ob["tile"]].append(ob)
        _OBS_CACHE["all"] = d
    return _OBS_CACHE["all"].get(tile, [])


def pilot_recount():
    """T_r03_c04 位置层独立重数：真值节点（图纸坐标→图块 px）与机器节点最近邻配对。"""
    truth = json.loads((ROOT / "code" / "truth_T_r03_c04.json").read_text())
    metrics = json.loads((ROOT / "qa" / "tiles" / "T_r03_c04"
                          / "acceptance_metrics_20261207_232726.json").read_text())
    params = json.loads((ROOT / "qa" / "tiles" / "T_r03_c04" / "params.json").read_text())
    bbox = params["bbox_drawing"]  # [x0, y0, x1, y1]，px 原点在左上
    f = metrics["formal"]
    nodes = params["formal_topology"]["nodes"]
    segs = params["formal_topology"]["segments"]
    # 真值节点图纸坐标 → 图块 px：x_px=(x-x0)*8，y_px=(y1-y)*8（y 向上）
    pairs = {}
    used = set()
    for tn in truth["nodes"]:
        tx = (tn["x"] - bbox[0]) * 8.0
        ty = (bbox[3] - tn["y"]) * 8.0
        best, bestd = None, 1e9
        for n in nodes:
            d = float(np.hypot(n["px"][0] - tx, n["px"][1] - ty))
            if d < bestd:
                best, bestd = n["machine_id"], d
        if bestd <= PILOT_MATCH_TOL:
            pairs[tn["label"]] = {"machine_id": best, "dist_px": round(bestd, 1)}
            used.add(best)
    frozen_pairs = f["node_pairs_position"]
    # 只比对冻结的 12 个可比标签；其余真值节点（如 B_* 分支点）的位置配对另列
    agree = {k: v for k, v in pairs.items()
             if k in frozen_pairs and frozen_pairs[k] == v["machine_id"]}
    disagree = {k: (v["machine_id"], frozen_pairs[k]) for k, v in pairs.items()
                if k in frozen_pairs and frozen_pairs[k] != v["machine_id"]}
    missing = {k: v for k, v in frozen_pairs.items() if k not in pairs}
    extra_pairs = {k: v for k, v in pairs.items() if k not in frozen_pairs}
    return {
        "truth_nodes": len(truth["nodes"]), "truth_edges": len(truth["edges"]),
        "machine_nodes": len(nodes), "machine_segments": len(segs),
        "position_pairs_recounted": len(pairs),
        "position_pairs_frozen": len(frozen_pairs),
        "agree": agree, "disagree": disagree, "missing_vs_frozen": missing,
        "extra_pairs_noncomparable": extra_pairs,
        "position_match_consistent": (len(disagree) == 0 and len(missing) == 0
                                     and len(agree) == len(frozen_pairs)),
        "frozen_summary": {
            "nodes": {"TP": f["node_tp"], "FP": f["node_fp"], "FN": f["node_fn"],
                      "precision": f["node_precision"], "recall": f["node_recall"]},
            "edges": {"TP": f["edge_tp"], "FP": f["edge_fp_false_connections"],
                      "FN": f["edge_fn"], "precision": f["edge_precision"],
                      "recall": f["edge_recall"]},
            "comparable_truth_nodes": 12, "comparable_truth_edges": f["comparable_truth_edges"],
            "machine_nodes_check": "TP 11 + 类型错 1 + FP 13 = 25",
            "machine_edges_check": "TP 6 + FP 16 = 22",
            "missed_truth_nodes": f["errors"]["missed_truth_nodes"],
            "extra_machine_nodes": f["errors"]["extra_machine_nodes"],
            "length": {"hit": f["length_hit"], "total": f["length_total"],
                       "accuracy": f["length_label_accuracy"]},
            "ocr_label": {"hit": f["ocr_label_hit"], "total": f["ocr_label_total"],
                          "accuracy": f["ocr_label_accuracy"]}},
        "note": ("位置层重数与冻结指标逐项一致时，节点 TP/FP/FN 与边 TP/FP/FN 沿用冻结"
                 "指标（v2 口径）；机器节点类型多为“待确认”，无法从 params.json 再推类型。"),
    }


def make_crops(worst10, results):
    """最严重 10 块各裁一处放大图（优先 wire-like 漏线候选中心 400×400px，
    其次最大疑似候选，再次首个异常段中点）。"""
    crops = []
    cdir = OUTDIR / "crops"
    cdir.mkdir(parents=True, exist_ok=True)
    for tile in worst10:
        r = results[tile]
        overlay = PKG / tile / f"{tile}_overlay.png"
        if not overlay.exists():
            continue
        im = cv2.imread(str(overlay))
        if im is None:
            continue
        H, W = im.shape[:2]
        cx, cy, why = None, None, ""
        if r.get("missed_wire_like"):
            m = r["missed_wire_like"][0]
            cx, cy = m["center_px"]
            why = f"wire-like 漏线候选 area={m['area_px']}px bbox={m['bbox_px']}"
        elif r.get("missed_candidates"):
            m = r["missed_candidates"][0]
            cx, cy = m["center_px"]
            why = f"疑似漏线候选 area={m['area_px']}px bbox={m['bbox_px']}"
        elif r.get("bad_segments"):
            cx, cy = r["bad_segments"][0]["mid_px"]
            why = f"异常段 {r['bad_segments'][0]['seg_id']}"
        elif r.get("bad_nodes"):
            cx, cy = r["bad_nodes"][0]["px"]
            why = f"异常节点 {r['bad_nodes'][0]['machine_id']}"
        else:
            cx, cy = W // 2, H // 2
            why = "块中心（无单点定位）"
        cx, cy = int(cx), int(cy)
        x1, y1 = max(0, cx - 400), max(0, cy - 400)
        x2, y2 = min(W, cx + 400), min(H, cy + 400)
        crop = im[y1:y2, x1:x2]
        # 放大 1.5 倍并标中心
        crop = cv2.resize(crop, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_NEAREST)
        ccx, ccy = int((cx - x1) * 1.5), int((cy - y1) * 1.5)
        cv2.circle(crop, (ccx, ccy), 18, (0, 0, 255), 3)
        name = f"{tile}_worst.png"
        cv2.imwrite(str(cdir / name), crop)
        crops.append({"tile": tile, "file": f"qa/muse_tile_audit_20261213/crops/{name}",
                      "center_px": [cx, cy], "crop_px": [x1, y1, x2, y2], "why": why})
    return crops


if __name__ == "__main__":
    sys.exit(main())
