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
  boundary     边界穿越：按 manifest 的方向邻接关系逐条核对（E/W/N/S）——
               穿越点的 `sides` 决定方向，`neighbors[方向]` 决定应检查的
               相邻块；对每个（穿越点，方向，相邻块）分别量到该块骨架的
               距离，> 5px 记边界断线（gap），骨架为空另记
               `neighbor_skel_empty`。不跨邻块取最小距离（旧版取所有
               包含该点的图块中最小距离，掩盖了 10 处断线，见 GPT 复核
               F2）。`nbrs` 参数本轮真正使用。全部已核对行（含通过行）
               存入 `boundary_rows`（每行：距离、阈值、骨架是否为空、
               映射是否越界）；overlap 区域（60 图纸单位重叠带）内穿越点
               的方向归属以登记表 `sides` 为准，角点（sides 含两方向）
               按两方向分别核对、各记一行，`sides` 缺失时按图纸坐标与
               本块 bbox 四边的距离（<=5 图纸单位）推导。
  ocr          OCR 框中心距最近正式段（无正式段时距骨架）> 60px 记孤儿标签；
               仅作量测指标，不计入结论（表/注释文字本就远离路径）。
  missed_wire  疑似漏线候选再分 wire-like：PCA 主轴长度 >= 150px 且
               次轴宽度 <= 60px，再加骨架单曲线检验（skimage 细化后
               端点恰为 2、分支点为 0、骨架长 >= 100px）；表行/文字行/
               影线条虽细长但骨架多分支，一律排除。再分类（第 3 节后）：
               中心距正式段 <= 5px 的是骨架漏段（拓扑里有线，只是骨架
               断了），不算遗漏；1–2px 横线落在 tables_masked 的 y 带
               内且 x 与掩膜相邻的是表横线（掩膜缺口/外沿），不算遗漏。
               只剩单曲线才判线状遗漏。结论措辞为“当前筛查器未确认
               漏线”，筛查阴性不是“不存在漏线”的证明；18 条表横线逐
               条保留裁切图与人工确认状态（T_r04_c09 上一轮已看图确认，
               其余待人工确认），短线/分叉线/遮挡断线是本筛查器的召回
               盲区，见报告。
  pilot        T_r03_c04：真值节点→机器节点全局一对一分配（Hungarian，
               scipy 不可用时退回按距离贪心并注明方法；160px 容差
               = 20 图纸单位；冻结 12 对实测距离 15.9–153.9px，160px 为
               盖住冻结 spread 的最小整容差；y 翻错时距离 460–2091px，
               故映射本身已验证）；只比对冻结的 12 个可比标签，其余
               真值节点配对另列；输出未匹配真值/机器节点与重复候选。
  seg_sampling 正式段贴骨架量测先沿 path_px 折线按 1px 等距插值再
               取距离变换值（F7：path_px 实测中位间距 5px、P95 7.1px、
               最大 1651px，直接取顶点会漏掉长线段中间的偏离）。
               段上覆盖与 OCR 参考掩膜同样用插值后采样点。

逐块结论（量测口径未冻结前不称“错误”）：疑似遗漏（有 wire-like
漏线候选）/ 量测超差（待工程口径确认）（段/节点/端点/边界量测
超差，或骨架有提取而正式拓扑为空）/ 无法判断（空拓扑且有墨迹无
骨架，无法区分原图无路径与管线未提取）/ 正确 / 空白/无对象。
结论栏已删除“明确几何错误”分类（中-6：无任何分支能产出它，也无
已冻结的判定规则，占位分类删掉、不留死分类；待工程口径冻结、定出
可执行规则后再补）。所有超差都只是临时量测口径下的超差，工程门槛
尚未冻结（见 GPT 复核 F4）。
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
INTERP_STEP_PX = 1.0     # F7：段贴骨架量测沿折线的插值步长 px
TABLE_LINE_REREVIEW_CONFIRMED = {
    ('T_r04_c06', 1384),
    ('T_r04_c06', 1434),
    ('T_r04_c06', 1534),
    ('T_r04_c06', 1584),
    ('T_r04_c06', 1634),
    ('T_r04_c06', 1684),
    ('T_r04_c06', 1734),
    ('T_r04_c06', 1784),
    ('T_r04_c06', 2085),
    ('T_r04_c06', 2135),
    ('T_r04_c09', 2085),
    ('T_r04_c09', 2135),
    ('T_r04_c09', 2191),
    ('T_r04_c09', 2271),
    ('T_r04_c10', 2085),
    ('T_r04_c10', 2135),
    ('T_r04_c10', 2191),
    ('T_r04_c10', 2271),
}  # 2026-12-14 处置：旧「已人工确认」撤销（同模型两轮判读+空overlay+候选漏检），
# GPT 独立复审（PR #5）盲审定性 18/18 为表格行分隔线。键 {(tile, 中心 y px)}。
# 上一轮只确认到 y 带级别（T_r04_c09 的 4 条同属 y=2085–2271 缺口带），
# 无逐条看图记录，故本轮 18 条全部标“待人工确认”；以后逐条看图确认
# 后把 (tile, int(中心 y)) 加进本集合，不要按块 blanket 标记。


def table_rule_check_status(tile, center_y):
    """表横线定性状态按逐条键查，不按块 blanket 标记。"""
    if (tile, int(round(float(center_y)))) in TABLE_LINE_REREVIEW_CONFIRMED:
        return "表格行线（GPT独立复审定性，2026-12-14）"
    return "待人工确认"

# 三块表格网格 23 个 y 位置（px，完整性独立检查枚举，2026-12-14）：
# 整体排除出主路径/分支/长度计算。竖/斜/弧/断续线未覆盖，门禁另卡补。
TABLE_GRID_Y_POSITIONS_PX = (1116, 1166, 1216, 1284, 1334, 1384, 1434,
                             1484, 1534, 1584, 1634, 1684, 1734, 1784,
                             1834, 1885, 1935, 1985, 2035, 2085, 2135,
                             2191, 2271)
_PATH_SPACING_ALL = []   # 全局 path_px 相邻点间距（65 块汇总，供 main() 出整体分布）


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


def interpolate_polyline(pts, step=INTERP_STEP_PX):
    """F7：沿折线按 step px 等距插值（含首尾点），返回采样点数组。

    path_px 实测中位间距 5px，直接取顶点量距离变换会漏掉长线段中间
    的偏离；插值后采样点间距 <= step，段均距/P95/最大值才可信。
    """
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) < 2:
        return pts.astype(np.float32)
    # Y8c/低-5b：先剔除连续重复点（零长子段），否则 cum 出现重复值、
    # np.interp 在非严格递增横坐标上行为未定义；去重后首尾坐标不变。
    keep = np.ones(len(pts), dtype=bool)
    keep[1:] = np.any(np.diff(pts, axis=0) != 0, axis=1)
    pts = pts[keep]
    if len(pts) < 2:
        return pts.astype(np.float32)
    seg = np.diff(pts, axis=0)
    seg_len = np.hypot(seg[:, 0], seg[:, 1])
    total = float(seg_len.sum())
    if total == 0:
        return pts[:1].astype(np.float32)
    n = max(int(np.ceil(total / step)), 1)
    dists = np.linspace(0.0, total, n + 1)
    cum = np.concatenate([[0.0], np.cumsum(seg_len)])
    out = np.empty((n + 1, 2), dtype=np.float64)
    out[:, 0] = np.interp(dists, cum, pts[:, 0])
    out[:, 1] = np.interp(dists, cum, pts[:, 1])
    return out.astype(np.float32)


def pair_segment_endpoints(ends, end_nodes, node_xy, exit_flags, shape):
    """F1：按段声明的 end_nodes 配对段端点，不用“最近任意节点”。

    ends: [端点0 xy, 端点1 xy]（np 数组）；end_nodes: 段声明的两个节点 id；
    exit_flags: [bool, bool] 该端是否为边界出口（出口端不配对、不判）；
    shape: (H, W) 图块像素尺寸，用于节点越界检查。
    路径方向可能反转：比较直连与交换两种分配的总误差，取最小的一种
    （总误差只计非出口端；中-3 取舍：出口端不参与方向判定——出口端
    的声明节点可能在邻块，不宜按本块坐标计距；分歧情形见测试
    “F1 出口端分歧”）。返回 (paired, unpaired)：
    paired 每项 {end_index, declared_node_id, dist_px, assignment}；
    unpaired 每项 {end_index, reason, detail}，reason ∈
    end_nodes_count / duplicate_node / missing_node / out_of_bounds。
    中-1：声明节点逐个判有效（在节点表内且在界内），只有一个无效时
    仍把有效节点配给距其最近的非出口端，同时保留无效节点的 unpaired
    记录；只有两个声明节点都无效时整段不配对。两端声明同一节点
    （duplicate_node）时：该节点有效则两端各测其距该节点的距离
    （assignment 记 "duplicate"），并仍记一条 duplicate_node 记录，
    使重复声明不静默消失；该节点无效则整段不配对。
    """
    paired, unpaired = [], []
    if len(end_nodes) != 2:
        unpaired.append({"end_index": None, "reason": "end_nodes_count",
                         "detail": "end_nodes n=%d" % len(end_nodes)})
        return paired, unpaired
    H, W = shape

    def _valid(nid):
        if nid not in node_xy:
            return False, "missing_node", "声明节点 %s 不在节点表中" % nid
        x, y = node_xy[nid]
        if not (0 <= float(x) < W and 0 <= float(y) < H):
            return False, "out_of_bounds", "声明节点 %s px=%s 越界" % (
                nid, [round(float(v), 1) for v in node_xy[nid]])
        return True, None, None

    def _nearest_non_exit_end(nid):
        """距声明节点最近的非出口端下标；两端都出口时返回 None。"""
        idx = [i for i in range(2) if not exit_flags[i]]
        if not idx:
            return None
        d = [float(np.linalg.norm(ends[i] - node_xy[nid])) for i in idx]
        return idx[int(np.argmin(d))]

    if end_nodes[0] == end_nodes[1]:
        ok, reason, detail = _valid(end_nodes[0])
        if not ok:
            unpaired.append({"end_index": None, "reason": reason, "detail": detail})
            return paired, unpaired
        for i in range(2):
            if exit_flags[i]:
                continue
            paired.append({"end_index": i, "declared_node_id": end_nodes[0],
                           "dist_px": float(np.linalg.norm(ends[i] - node_xy[end_nodes[0]])),
                           "assignment": "duplicate"})
        unpaired.append({"end_index": None, "reason": "duplicate_node",
                         "detail": "end_nodes 均为 %s" % end_nodes[0]})
        return paired, unpaired
    valid = [_valid(nid) for nid in end_nodes]
    if not valid[0][0] and not valid[1][0]:
        for ok, reason, detail in valid:
            unpaired.append({"end_index": None, "reason": reason, "detail": detail})
        return paired, unpaired
    if valid[0][0] != valid[1][0]:
        # 只有一个声明节点有效：配给距其最近的非出口端，无效节点记 unpaired。
        j = 0 if valid[0][0] else 1
        _ok, reason, detail = valid[1 - j]
        unpaired.append({"end_index": None, "reason": reason, "detail": detail})
        i = _nearest_non_exit_end(end_nodes[j])
        if i is None:
            return paired, unpaired
        assignment = "straight" if i == j else "swapped"
        paired.append({"end_index": i, "declared_node_id": end_nodes[j],
                       "dist_px": float(np.linalg.norm(ends[i] - node_xy[end_nodes[j]])),
                       "assignment": assignment})
        return paired, unpaired
    d = [[float(np.linalg.norm(ends[i] - node_xy[end_nodes[j]]))
          for j in range(2)] for i in range(2)]
    # 只计非出口端：两端都出口时无配对；一端出口时按另一端择优
    idx = [i for i in range(2) if not exit_flags[i]]
    if not idx:
        return paired, unpaired
    straight = sum(d[i][i] for i in idx)
    swapped = sum(d[i][1 - i] for i in idx)
    assignment = "straight" if straight <= swapped else "swapped"
    for i in idx:
        j = i if assignment == "straight" else 1 - i
        paired.append({"end_index": i, "declared_node_id": end_nodes[j],
                       "dist_px": d[i][j], "assignment": assignment})
    return paired, unpaired


def assign_pilot_pairs(truth_xy, machine_xy, tol):
    """F3：真值节点→机器节点全局一对一分配。

    truth_xy: [(label, (x, y)), ...]；machine_xy: [(machine_id, (x, y)), ...]。
    优先 Hungarian（scipy.optimize.linear_sum_assignment，代价 > tol 的
    配对记大代价、事后按 tol 过滤）；scipy 不可用时退回按距离升序贪心，
    并在 method 中注明。返回 {pairs, unmatched_truth, unmatched_machine,
    contested, method}；contested 是“最近机器节点被多个真值节点同时
    指为最近”的真值标签（分配前的一对多冲突，供复核）。
    """
    pairs, contested = {}, {}
    if not truth_xy or not machine_xy:
        return {"pairs": pairs,
                "unmatched_truth": [t[0] for t in truth_xy],
                "unmatched_machine": [m[0] for m in machine_xy],
                "contested": contested, "method": "no_candidates"}
    cost = np.array([[float(np.hypot(tx - mx, ty - my))
                      for (_mid, (mx, my)) in machine_xy]
                     for (_lab, (tx, ty)) in truth_xy], dtype=np.float64)
    nearest = {}
    for ti, (_lab, _xy) in enumerate(truth_xy):
        mi = int(np.argmin(cost[ti]))
        if cost[ti, mi] <= tol:
            nearest.setdefault(mi, []).append(truth_xy[ti][0])
    for mi, labs in nearest.items():
        if len(labs) > 1:
            for lab in labs:
                contested[lab] = machine_xy[mi][0]
    BIG = 1e9

    def _greedy():
        cands = sorted(((float(cost[ti, mi]), ti, mi)
                        for ti in range(len(truth_xy))
                        for mi in range(len(machine_xy))
                        if cost[ti, mi] <= tol))
        used_t, used_m, chosen = set(), set(), []
        for _d, ti, mi in cands:
            if ti in used_t or mi in used_m:
                continue
            used_t.add(ti)
            used_m.add(mi)
            chosen.append((ti, mi))
        return chosen

    method = "greedy_fallback_no_scipy"
    try:
        from scipy.optimize import linear_sum_assignment
        rows, cols = linear_sum_assignment(np.where(cost <= tol, cost, BIG))
        method = "hungarian_scipy"
        chosen = [(int(r), int(c)) for r, c in zip(rows, cols)
                  if cost[int(r), int(c)] <= tol]
    except ImportError:
        # Y8b：scipy 不可用时退回贪心（原只捕获 ImportError）。
        chosen = _greedy()
    except Exception:
        # Y8b：scipy 已装但加载/求解抛其他异常（如损坏的安装）时同样
        # 退回贪心，不让整轮试点重数中断；方法名区分两种降级。
        method = "greedy_fallback_scipy_error"
        chosen = _greedy()
    used_t = {ti for ti, _mi in chosen}
    used_m = {mi for _ti, mi in chosen}
    for ti, mi in chosen:
        lab = truth_xy[ti][0]
        pairs[lab] = {"machine_id": machine_xy[mi][0],
                      "dist_px": round(float(cost[ti, mi]), 1)}
    return {"pairs": pairs,
            "unmatched_truth": [truth_xy[ti][0] for ti in range(len(truth_xy))
                                if ti not in used_t],
            "unmatched_machine": [machine_xy[mi][0] for mi in range(len(machine_xy))
                                  if mi not in used_m],
            "contested": contested, "method": method}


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

    # T_r03_c04 试点独立重数（Y8a：包进 helper 的 try，失败只记错、
    # 不让整轮在 65 块跑完后崩溃、丢 results.json）
    _attach_pilot_recount(results, run_log)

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
    table_rule_crops = make_table_rule_crops(results)
    spacing = np.array(_PATH_SPACING_ALL, dtype=float) if _PATH_SPACING_ALL else np.zeros(0)

    out = {"generated_by": "code/muse_tile_audit_20261213.py",
           "generated_at": datetime.now().isoformat(),
           "run_seconds": (datetime.now() - t0).total_seconds(),
           "run_log": run_log,
           "method_revision": ("GPT 复核 F1–F7 修正（复核报告 328fee41）：端点按 end_nodes 配对、"
                               "边界逐方向邻块并逐行输出距离/阈值/骨架空否、试点 Hungarian 一对一、"
                               "结论分栏量测超差、表横线逐条证据、path_px 1px 插值采样"),
           "verdict_legend": {
               "疑似遗漏": "有 wire-like 漏线候选（需人工确认）",
               "量测超差（待工程口径确认）": "段/节点/端点/边界量测超差，或骨架有提取而正式拓扑为空；"
                                       "所用量测口径（5px/3px 等）是临时口径、不是已冻结验收门槛",
               "无法判断": "空拓扑且有墨迹无骨架，证据不足拒判",
               "正确": "非空拓扑且无量测超差、无漏线候选",
               "空白/无对象": "原图基本无墨迹的空白块"},
           "missed_wire_conclusion": "当前筛查器未确认漏线（筛查阴性，非不存在漏线的证明）",
           "missed_wire_blind_spots": [
               "短线（PCA 主轴 < 150px 的 wire-like 初筛门槛以下）",
               "分叉线（骨架分支点 > 0，被单曲线检验排除）",
               "遮挡后断成多段的真实线束路径（每段单独筛查）",
               "紧贴表区、穿过掩膜缺口或与表线同向的路径（可能被归为 table_rule）"],
           "path_spacing_px": {
               "n_gaps": int(len(spacing)),
               "median": round(float(np.median(spacing)), 2) if len(spacing) else None,
               "p95": round(float(np.percentile(spacing, 95)), 2) if len(spacing) else None,
               "max": round(float(spacing.max()), 2) if len(spacing) else None,
               "interp_step_px": INTERP_STEP_PX,
               "note": "path_px 相邻点间距分布；段贴骨架量测已按 interp_step_px 插值采样"},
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
               "interp_step_px": INTERP_STEP_PX,
               "endpoint_pairing": "declared end_nodes; best of straight/swapped",
               "pilot_assignment": "hungarian_scipy (greedy fallback if scipy missing or errors)",
               "blank_ink_max_px": BLANK_INK_MAX},
           "totals_recounted": dict(totals),
           "worst10": worst10,
           "crops": crops,
           "table_rule_crops": table_rule_crops,
           "tiles": results}
    (OUTDIR / "results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"tiles={len(tiles)} failures={run_log['failures']}")
    print("verdicts:", Counter(v.get("verdict", "?") for v in results.values()))
    print("totals:", dict(totals))
    print("worst10:", worst10)
    print("wrote", OUTDIR / "results.json")
    return 0


def check_boundary_rows(crossings, bbox, nbrs, all_bbox, dist_for,
                        tol_px=BOUNDARY_GAP_TOL_PX):
    """F2：按 manifest 方向邻接逐条核对边界穿越（纯核对逻辑，可单测）。

    crossings: 登记表 boundary_crossing 观测（每项含 drawing/sides/local_id）；
    bbox: 本块 bbox_drawing [x0,y0,x1,y1]；nbrs: manifest neighbors
    {方向: 相邻块}；all_bbox: {tile: bbox_drawing}；dist_for: 相邻块 ->
    该块骨架距离变换数组（np.inf 表示该像素无骨架；全 inf 表示骨架为空）。
    对每个（穿越点，方向，相邻块）各记一行：距离、阈值、骨架是否为空、
    映射是否越界；不跨邻块取最小距离（旧版取所有包含该点的图块中最小
    距离，会掩盖另一应接续邻块的断线）。
    overlap 归属：重叠带（60 图纸单位）内的穿越点归属哪个邻接方向以登记表
    sides 为准；角点（sides 含两方向）按两方向分别核对、各记一行；sides
    缺失时按图纸坐标与本块 bbox 四边的距离（<=5 图纸单位）推导。
    返回 (rows, gaps, outer)：rows 为全部已核对行（含通过行）；gaps 为
    其中 dist > tol 的断线行；outer 为该方向无 manifest 相邻块
    （整图外边界）、邻块不在 manifest 中，或 sides 缺失且推导不出方向
    （side 为 None、reason 为 sides_missing_uninferable）的记录。
    """
    rows, gaps, outer = [], [], []
    for c in crossings:
        dx, dy = c["drawing"]
        sides = list(c.get("sides") or [])
        if not sides:
            if abs(dx - bbox[0]) <= 5.0:
                sides.append("W")
            if abs(dx - bbox[2]) <= 5.0:
                sides.append("E")
            if abs(dy - bbox[1]) <= 5.0:
                sides.append("S")
            if abs(dy - bbox[3]) <= 5.0:
                sides.append("N")
        # Y8：sides 去重（保序），重复方向否则会产出完全相同的核对行、
        # 断线 gap 被 double-count（本轮登记表无重复，已核对）。
        sides = list(dict.fromkeys(sides))
        # Gimi 🟡-5：sides 为空且推导不出方向时记一条 outer 记录，不静默丢弃
        #（本轮 162 个穿越全部核对到了；登记表一旦有错点，旧逻辑会无声少算）。
        if not sides:
            outer.append({"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                          "side": None, "reason": "sides_missing_uninferable"})
            continue
        for side in sides:
            nb = (nbrs or {}).get(side)
            if not nb:
                outer.append({"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                              "side": side})
                continue
            # Y10：邻块不在 all_bbox 中时记入 outer，不抛 KeyError（main()
            # 的逐块 try 原会接住、只记该块“未跑成”，失败方式难看）。
            if nb not in all_bbox:
                outer.append({"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                              "side": side, "neighbor_tile": nb,
                              "neighbor_missing": True})
                continue
            bb = all_bbox[nb]
            d_nb = dist_for(nb)
            skel_empty = not bool(np.isfinite(d_nb).any())
            H, W = d_nb.shape
            raw_px = (dx - bb[0]) * 8.0
            raw_py = (bb[3] - dy) * 8.0
            # 低-2b：越界判定用舍入后的像素坐标（raw 3199.6 在 W=3200 内、
            # round 后 3200 已越界，须与夹取逻辑一致）。
            rx, ry = int(round(raw_px)), int(round(raw_py))
            out_of_range = bool(rx < 0 or rx >= W or ry < 0 or ry >= H)
            px = min(max(rx, 0), W - 1)
            py = min(max(ry, 0), H - 1)
            edge_dist = float(d_nb[py, px])
            if out_of_range:
                # 中-4：越界时不以夹取点距离直接判通过——有效距离 =
                # 越界偏移量（舍入后坐标超出邻块范围的欧氏距离）+
                # 边缘夹取点骨架距离；overshoot_px 随行记录。
                overshoot = float(np.hypot(max(0, -rx, rx - (W - 1)),
                                           max(0, -ry, ry - (H - 1))))
                dist = overshoot + edge_dist if np.isfinite(edge_dist) else float("inf")
            else:
                overshoot = 0.0
                dist = edge_dist
            row = {"local_id": c.get("local_id"), "drawing": c.get("drawing"),
                   "side": side, "neighbor_tile": nb,
                   "dist_px": round(dist, 1) if np.isfinite(dist) else None,
                   "threshold_px": tol_px,
                   "neighbor_skel_empty": skel_empty,
                   "mapped_out_of_range": out_of_range,
                   "overshoot_px": round(overshoot, 1),
                   "is_gap": bool(dist > tol_px)}
            rows.append(row)
            if row["is_gap"]:
                gaps.append(row)
    return rows, gaps, outer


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

    # 3. 正式段：是否贴合骨架；端点是否落在声明节点上
    # F7：段贴骨架先沿 path_px 折线按 1px 插值再量距离变换（path_px
    # 中位间距 5px，直接取顶点会漏长线段中间偏离）；F1：端点按段声明
    # 的 end_nodes 配对（直连/交换取总误差最小），不用最近任意节点。
    node_xy = {n["machine_id"]: np.array(n["px"], dtype=np.float32) for n in nodes}
    bad_segs, bad_endpoints = [], []
    endpoint_unpaired = []
    endpoint_pairing = {"paired_ends": 0, "border_exit_ends": 0}
    border_exits = 0
    seg_pts_all = []
    for s in segs:
        pts = polyline_points(s.get("path_px") or [])
        if len(pts) == 0:
            bad_segs.append({"seg_id": s.get("seg_id"), "reason": "path_px 为空"})
            continue
        if len(pts) >= 2:
            gaps = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
            _PATH_SPACING_ALL.extend(float(g) for g in gaps)
        sampled = interpolate_polyline(pts)
        seg_pts_all.append(sampled)
        xs = np.clip(sampled[:, 0].astype(int), 0, ink.shape[1] - 1)
        ys = np.clip(sampled[:, 1].astype(int), 0, ink.shape[0] - 1)
        d = d_skel[ys, xs]
        d = d[np.isfinite(d)]
        mean_d = float(d.mean()) if len(d) else float("inf")
        max_d = float(d.max()) if len(d) else float("inf")
        p95_d = float(np.percentile(d, 95)) if len(d) else float("inf")
        if mean_d > SEG_ON_SKEL_TOL:
            # 低-5a：mid_px 取插值采样点中点，与均距/P95/最大值同一口径
            #（原取原始 path_px 顶点中点，顶点稀疏时中点可能落在弦外）。
            bad_segs.append({"seg_id": s.get("seg_id"), "mean_dist_to_skel_px": round(mean_d, 2),
                             "p95_dist_px": round(p95_d, 2),
                             "max_dist_px": round(max_d, 2),
                             "sampled_points": int(len(sampled)),
                             "mid_px": [round(float(sampled[len(sampled) // 2][0]), 1),
                                        round(float(sampled[len(sampled) // 2][1]), 1)]})
        # 端点配对：边界出口端不与节点比对（出口端数单独计）
        ends = [pts[0], pts[-1]]
        exit_flags = [
            bool(end[0] <= BORDER_EXIT_PX or end[0] >= ink.shape[1] - 1 - BORDER_EXIT_PX
                 or end[1] <= BORDER_EXIT_PX or end[1] >= ink.shape[0] - 1 - BORDER_EXIT_PX)
            for end in ends]
        border_exits += sum(exit_flags)
        endpoint_pairing["border_exit_ends"] += sum(exit_flags)
        paired, unpaired = pair_segment_endpoints(
            ends, s.get("end_nodes") or [], node_xy, exit_flags, ink.shape)
        endpoint_pairing["paired_ends"] += len(paired)
        for u in unpaired:
            endpoint_unpaired.append({"seg_id": s.get("seg_id"), **u})
        for p in paired:
            if p["dist_px"] > ENDPOINT_NODE_TOL:
                bad_endpoints.append({"seg_id": s.get("seg_id"),
                                      "end_index": p["end_index"],
                                      "end_px": [round(float(ends[p["end_index"]][0]), 1),
                                                 round(float(ends[p["end_index"]][1]), 1)],
                                      "declared_node_id": p["declared_node_id"],
                                      "declared_node_dist_px": round(p["dist_px"], 1),
                                      "assignment": p["assignment"]})
    r["bad_segments"] = bad_segs
    # 坏端点全量存入（共 355 处，数据量小）：旧版只存每块前 10 处，
    # 附录 TOP 10 若按截断后清单取数，可能漏掉端点数 > 10 的块里的更大值。
    r["bad_endpoints"] = bad_endpoints
    r["bad_endpoints_total"] = len(bad_endpoints)
    r["bad_segments_total"] = len(bad_segs)
    r["border_exits_n"] = border_exits
    r["endpoint_unpaired"] = endpoint_unpaired
    r["endpoint_pairing"] = endpoint_pairing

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
            # F6 低-4：逐条查确认键（见 table_rule_check_status）；本轮
            # 集合为空，18 条全部“待人工确认”，不得以筛查分类代替人工确认。
            m["manual_check_status"] = table_rule_check_status(tile, m["center_px"][1])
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

    # 5. 边界穿越：F2——按 manifest 的方向邻接关系逐条核对（E/W/N/S），
    #    逻辑见 check_boundary_rows：每（穿越点，方向，相邻块）各记一行
    #    （boundary_rows，含通过行：距离、阈值、骨架是否为空、映射是否
    #    越界），不跨邻块取最小距离。overlap 区域方向归属以登记表 sides
    #    为准，角点按两方向分别核对。
    #    不配对登记表：同一穿越点在多块边界上重复登记，且相对块的对边
    #    相距 60 单位重叠带，点对点配对恒不匹配（首版 162/162 未配对
    #    即由此造成）。
    crossings = [o for o in obs if o["kind"] == "boundary_crossing"]
    rows, gaps, outer = check_boundary_rows(
        crossings, bbox, nbrs, all_bbox, get_skel_dist)
    r["boundary_total"] = len(crossings)
    r["boundary_checked"] = len(rows)  # 逐方向核对行数（穿越点×方向，含通过行）
    r["boundary_rows"] = rows
    r["boundary_outer"] = outer  # 该方向无 manifest 相邻块（整图外边界）
    # 低-1/低-2a：outer 中真正是核对失败的行（sides 推导不出方向、
    # 邻块不在 manifest 中）不进“整图外边界”放过，单独记并计入定性。
    boundary_errors = [o for o in outer
                       if o.get("reason") == "sides_missing_uninferable"
                       or o.get("neighbor_missing")]
    r["boundary_errors"] = boundary_errors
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

    # 结论（口径见报告；F4：量测口径未冻结前不称“错误”）：疑似遗漏只认
    # wire-like 漏线候选；非线状未解释墨迹（框/表/文字）只进筛查清单，
    # 不直接判遗漏。OCR 孤儿标签不计入结论（表/注释文字本就远离路径）。
    # 空拓扑且有墨迹无骨架时拒判。结论栏无“明确几何错误”分类
    # （中-6 已删：无任何分支能产出它，也无已冻结的判定规则）。
    verdict_basis = []
    if r["missed_wire_like_n"] > 0:
        verdict = "疑似遗漏"
        verdict_basis.append("missed_wire_like:%d" % r["missed_wire_like_n"])
    elif bad_segs or bad_nodes or degree_mismatch or bad_endpoints or gaps \
            or endpoint_unpaired or boundary_errors:
        verdict = "量测超差（待工程口径确认）"
        if bad_segs:
            verdict_basis.append("bad_segments:%d" % len(bad_segs))
        if bad_nodes:
            verdict_basis.append("bad_nodes:%d" % len(bad_nodes))
        if degree_mismatch:
            verdict_basis.append("degree_mismatch:%d" % len(degree_mismatch))
        if bad_endpoints:
            verdict_basis.append("bad_endpoints:%d" % len(bad_endpoints))
        if gaps:
            verdict_basis.append("boundary_gaps:%d" % len(gaps))
        if endpoint_unpaired:
            # 中-2：未配对端点（缺节点/重复/越界/数量不对）进定性判定，
            # 不再静默判“正确”。
            verdict_basis.append("endpoint_unpaired:%d" % len(endpoint_unpaired))
        if boundary_errors:
            verdict_basis.append("boundary_errors:%d" % len(boundary_errors))
    elif r["formal_topology_empty"]:
        if r["ink_px"] >= BLANK_INK_MAX and r["skel_px"] >= BLANK_SKEL_MAX:
            verdict = "量测超差（待工程口径确认）"  # 骨架有提取、正式拓扑为空
            verdict_basis.append("empty_topology_with_skeleton")
            r["empty_topology_note"] = "骨架有提取、正式拓扑为空"
        elif r["ink_px"] >= BLANK_INK_MAX:
            verdict = "无法判断"
            r["empty_topology_note"] = "原图有墨迹但骨架/拓扑均无提取，证据不足拒判"
        else:
            verdict = "空白/无对象"
            r["empty_topology_note"] = "空白块：原图基本无墨迹"
    else:
        verdict = "正确"
        if r["missed_n"] > 0:
            r["note"] = "有未解释墨迹，但无 wire-like 候选（筛查清单见 missed_candidates）"
    r["verdict"] = verdict
    r["verdict_basis"] = verdict_basis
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


def _attach_pilot_recount(results, run_log):
    """Y8a：把试点重数挂到 results["T_r03_c04"] 上。

    pilot_recount() 抛错（T_r03_c04 当块失败、试点输入缺失）或该块
    不在 results 里时，只记 pilot_recount_error，不抛、不丢整轮结果。
    返回 pilot_recount() 的返回值，失败时返回 None。
    """
    try:
        pilot = pilot_recount()
    except Exception as e:  # noqa: BLE001 - 试点失败不中断整轮
        err = "%s: %s" % (type(e).__name__, e)
        run_log["pilot_recount_error"] = err
        results.setdefault("T_r03_c04", {})["pilot_recount_error"] = err
        return None
    results.setdefault("T_r03_c04", {})["pilot_recount"] = pilot
    return pilot


def pilot_recount():
    """T_r03_c04 位置层独立重数：真值节点（图纸坐标→图块 px）与机器节点
    全局一对一分配（F3：Hungarian，scipy 不可用时退回贪心并注明方法），
    不再逐个真值节点独立找最近机器节点（旧版 used 集合声明了却未用
    于排除重复分配，多个真值节点可配给同一机器节点）。"""
    truth = json.loads((ROOT / "code" / "truth_T_r03_c04.json").read_text())
    metrics = json.loads((ROOT / "qa" / "tiles" / "T_r03_c04"
                          / "acceptance_metrics_20261207_232726.json").read_text())
    params = json.loads((ROOT / "qa" / "tiles" / "T_r03_c04" / "params.json").read_text())
    bbox = params["bbox_drawing"]  # [x0, y0, x1, y1]，px 原点在左上
    f = metrics["formal"]
    nodes = params["formal_topology"]["nodes"]
    segs = params["formal_topology"]["segments"]
    # 真值节点图纸坐标 → 图块 px：x_px=(x-x0)*8，y_px=(y1-y)*8（y 向上）
    truth_xy = [ (tn["label"], ((tn["x"] - bbox[0]) * 8.0,
                                 (bbox[3] - tn["y"]) * 8.0))
                 for tn in truth["nodes"] ]
    machine_xy = [ (n["machine_id"], (float(n["px"][0]), float(n["px"][1])))
                   for n in nodes ]
    assigned = assign_pilot_pairs(truth_xy, machine_xy, PILOT_MATCH_TOL)
    pairs = assigned["pairs"]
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
        "assignment_method": assigned["method"],
        "pairs": pairs,
        "unmatched_truth": assigned["unmatched_truth"],
        "unmatched_machine": assigned["unmatched_machine"],
        "contested_nearest": assigned["contested"],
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
            # Y9 同款：overlay 缺失时留一条记录，不静默跳过（本轮 10/10 齐全，无影响）。
            crops.append({"tile": tile, "missing_overlay": True, "file": None})
            continue
        im = cv2.imread(str(overlay))
        if im is None:
            crops.append({"tile": tile, "missing_overlay": True, "file": None})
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


def make_table_rule_crops(results):
    """F6：18 条表横线逐条裁切图证据（每条 1 张，中心 800×800px 区域
    1.5 倍放大标中心），与 manual_check_status 一一对应，供人工逐条复核。"""
    crops = []
    cdir = OUTDIR / "crops"
    cdir.mkdir(parents=True, exist_ok=True)
    for tile in sorted(results):
        r = results[tile]
        if not isinstance(r, dict) or not r.get("table_rules"):
            continue
        overlay = PKG / tile / f"{tile}_overlay.png"
        if not overlay.exists():
            # Y9：overlay 缺失时留一条记录，不静默跳过（否则某块的表横线
            # 证据会无声缺失；本轮 18/18 齐全，无影响）。
            crops.append({"tile": tile, "missing_overlay": True, "file": None})
            continue
        im = cv2.imread(str(overlay))
        if im is None:
            crops.append({"tile": tile, "missing_overlay": True, "file": None})
            continue
        H, W = im.shape[:2]
        for i, m in enumerate(r["table_rules"]):
            cx, cy = int(m["center_px"][0]), int(m["center_px"][1])
            x1, y1 = max(0, cx - 400), max(0, cy - 400)
            x2, y2 = min(W, cx + 400), min(H, cy + 400)
            crop = im[y1:y2, x1:x2]
            crop = cv2.resize(crop, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_NEAREST)
            ccx, ccy = int((cx - x1) * 1.5), int((cy - y1) * 1.5)
            cv2.circle(crop, (ccx, ccy), 18, (0, 0, 255), 3)
            name = f"{tile}_tablerule_{i + 1}.png"
            cv2.imwrite(str(cdir / name), crop)
            crops.append({"tile": tile, "file": f"qa/muse_tile_audit_20261213/crops/{name}",
                          "center_px": [cx, cy], "crop_px": [x1, y1, x2, y2],
                          "bbox_px": m["bbox_px"], "area_px": m["area_px"],
                          "manual_check_status": m.get("manual_check_status", "待人工确认"),
                          "why": "表横线逐条证据（table_rule）"})
    return crops


if __name__ == "__main__":
    sys.exit(main())
