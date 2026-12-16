#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GPT 第十九轮图片代码分析 · 独立代码测量脚本（2026-12-13）

范围说明（先写清楚，避免冒充验收）：
- 本脚本只对 22 张冲突证据卡 CG001-CG022 做独立代码测量：输入完整性、
  全局弧折线几何复算、源块渲染图像素测量、证据卡焦点面板标签遮挡复算，
  并与各 JSON 的 manual_truth 逐组对照。
- 输入配对（按任务书原文）：图与几何 JSON 取 v2 集
  qa/stitch_pilot/conflict_evidence_cards_20261212/（含③焦点放大图）；
  manual_truth 取 v1 集 qa/stitch_pilot/conflict_evidence_cards_20261210/
  （人工标注已写回该集）。两版几何字段已逐项核对一致，仅 missing_fields
  口径与 notes 不同。
- 它不是第十九轮验收报告：按远程 main 纠正版任务书
  （docs/请GPT逐块对照验收_任务_20261213.md，main f31e763b），
  22 张卡是按已有拼接结果生成的局部证据图，不能冒充原始图纸与提取结果
  的逐块对照验收；第十九轮验收以 65 块逐块对照验收包为准。
- 只读分析：不改生产代码、不改人工真值 JSON、不改证据卡原图；
  只写本脚本输出目录（默认 qa/gpt_image_analysis_20261213/）与 stdout。

坐标口径（按独立检查文档 §三.2）：
- 图纸坐标：x 向右、y 向上，单位为图纸单位；源渲染图 8 px/单位，
  px=(x-x1)*8，py=(y2-y)*8。
- 角度：图纸角以 +x 轴为 0°、逆时针为正（y 向上）；面板/图像角以 +x 为 0°、
  顺时针为正（y 向下），两者互为相反数；本报告一律报图纸角并注明。
- 距离同时报图纸单位值与像素值（8 px/单位）。
- 图像几何候选与工程拓扑结论分开写：本脚本只输出测量事实与“与 manual_truth
  是否一致”；“工程上是不是真实连通”不在本脚本内下结论，证据不足时写判不了。

运行环境：Python 3.12 + OpenCV + numpy + Pillow（本仓库实测用
~/.venv-pw/bin/python）。用法示例：
    ~/.venv-pw/bin/python code/gpt_image_analysis_20261213.py
    ~/.venv-pw/bin/python code/gpt_image_analysis_20261213.py --groups CG008 CG021
退出码：0=全部组完成；2=有组未跑成（原因见 results.json 与报告）；
1=输入缺失等致命错误。
"""
import argparse
import hashlib
import json
import math
import sys
import time
import traceback
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CODE_DIR = Path(__file__).resolve().parent
ROOT = CODE_DIR.parent
# 图与几何 JSON：v2 卡（20261212，含③焦点放大图），即任务书指定的 Dropbox
# evidence_cards_20261212/ 对应本地集；manual_truth 以 v1 卡（20261210，
# 人工标注已写回该集）为准——任务书原文：“逐张核对与
# qa/stitch_pilot/conflict_evidence_cards_20261210/CG0XX_evidence.json 的
# manual_truth 是否一致”。两版几何字段已逐项核对一致，仅 missing_fields 口径
# 与 notes 不同（v2 口径，见报告）。
CARDS_DIR = ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261212"
TRUTH_DIR = ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
STITCH_PATH = ROOT / "qa/stitch_pilot/stitch_result_65tiles.json"

PPU = 8.0  # 源渲染图：每图纸单位 8 px
CARD_W = 2400
CARD_MARGIN = 40
PANEL_W_MAX = CARD_W - 2 * CARD_MARGIN  # 2320
FOCUS_MARGIN = 10.0
FOCUS_MIN_SPAN = 20.0
FOCUS_MAX_H = 1400
GA_COLORS = ["#D62728", "#1F77B4", "#2CA02C", "#FF7F0E", "#9467BD",
             "#17BECF", "#E377C2", "#7F7F7F"]
CE_COLORS = ["#D62728", "#1F77B4", "#2CA02C", "#FF7F0E", "#9467BD", "#8C564B"]
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# 判定阈值（写死在脚本里，报告引用此处数值，不另编）：
T_DIST_SMALL_UNITS = 0.25     # 附着点间距判“贴合”的上限（图纸单位）= 2 个渲染像素；
                              # 附着点坐标经像素取整（0.125 单位/像素），复算值与存值在小间距时
                              # 差 0.05~0.125 单位（1 像素内），故上限取 2 像素，见报告 §口径差异。
T_TANGENT_ALIGN_DEG = 15.0    # 弧切线方向差判“同向”的上限
T_TANGENT_SEPARATE_DEG = 3.0  # 两候选边切线差之差参考界（2026-12-15 起只作参考量，
                              # 不再单独判“可区分”，见 T_DIST_SEPARATE_UNITS 注）
T_DIST_SEPARATE_UNITS = 0.25  # 两候选边附着间距之差的参考误差界（图纸单位）：
                              # 坐标精度 0.125 单位/像素，单个间距量化差约 ±0.125，
                              # 两间距之差误差界取 0.25（2 像素，与贴合上限同口径）。
                              # 注意（2026-12-15 GPT 第三轮复审 P1）：间距差超此界
                              # 本身不能证明存在唯一可选候选（反例：三候选距离
                              # 0.60/1.00/1.05 全部不合法，最大差 0.45 却无一可选），
                              # 故 candidate_separation 只作参考量；“代码可区分”
                              # 须恰有一候选可靠 pass、其余全部可靠 fail 且候选
                              # 集合完整（见 _candidate_state/_candidate_set）。
# P2（2026-12-15 GPT 第三轮复审）：0.25 不是已吸收量化误差的工程容差，
# 而是名义贴合阈值；单个间距量化不确定度 ±0.125 须显式建 unknown 带：
#   d <= 0.25-0.125=0.125        可靠 pass（真值上界仍 <=0.25）
#   0.125 < d <= 0.25+0.125=0.375 unknown（真值可能跨过 0.25，不硬切分）
#   d > 0.375                     可靠 fail（真值下界仍 >0.25）
T_DIST_QUANT_UNCERTAINTY_UNITS = 0.125
T_DIST_PASS_MAX_UNITS = T_DIST_SMALL_UNITS - T_DIST_QUANT_UNCERTAINTY_UNITS
T_DIST_FAIL_MIN_UNITS = T_DIST_SMALL_UNITS + T_DIST_QUANT_UNCERTAINTY_UNITS
T_FOCUS_INK_UNITS = 2.0       # 焦点处最近墨迹距离判“有线经过”的上限
T_DUP_OVERLAP = 0.80          # 重复观测：短弧被覆盖比例下限
T_DUP_PERP_UNITS = 0.50       # 重复观测：平均垂距上限（图纸单位）
T_DUP_DIR_DEG = 10.0          # 重复观测：方向差上限
RADIAL_RADII_PX = (12, 24, 48, 96, 192)  # 源图墨迹径向簇采样半径（px）
WIDE_CONTEXT_UNITS = 180.0    # CG008 加宽窗口：焦点外扩/侧（图纸单位）


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------- R6：冻结输入 manifest 门禁 ----------------
INPUT_MANIFEST_REL = "qa/gpt_image_analysis_20261213/input_manifest_frozen.json"


def verify_frozen_inputs(expected, root, relpaths):
    """逐项比对冻结 manifest。expected={relpath:{bytes,sha256}}。
    返回问题列表，每项 {path, class: 输入缺失|字节不符|哈希不符, ...}；
    无问题返回 []。manifest 未登记的路径 class=未登记。"""
    problems = []
    for rel in relpaths:
        exp = expected.get(rel)
        if exp is None:
            problems.append({"path": rel, "class": "未登记"})
            continue
        path = Path(root) / rel
        if not path.exists():
            problems.append({"path": rel, "class": "输入缺失"})
            continue
        size = path.stat().st_size
        if size != exp["bytes"]:
            problems.append({"path": rel, "class": "字节不符",
                             "expected_bytes": exp["bytes"], "actual_bytes": size})
            continue
        digest = sha256_file(path)
        if digest != exp["sha256"]:
            problems.append({"path": rel, "class": "哈希不符",
                             "expected_sha256": exp["sha256"],
                             "actual_sha256": digest})
    return problems


def group_input_relpaths(gid):
    return ["qa/stitch_pilot/conflict_evidence_cards_20261212/%s_evidence.png" % gid,
            "qa/stitch_pilot/conflict_evidence_cards_20261212/%s_evidence.json" % gid,
            "qa/stitch_pilot/conflict_evidence_cards_20261210/%s_evidence.json" % gid]


def parse_input_manifest_text(text):
    """解析冻结 manifest JSON，检测重复键（json 默认会静默覆盖）。
    返回 (manifest_dict_or_None, problems)。problems 每项 {path, class, ...}。"""
    problems = []

    def _hook(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                problems.append({"path": k, "class": "manifest重复键"})
            obj[k] = v
        return obj

    try:
        manifest = json.loads(text, object_pairs_hook=_hook)
    except Exception as e:  # noqa: BLE001
        return None, [{"path": INPUT_MANIFEST_REL, "class": "manifest损坏",
                       "detail": str(e)}]
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        problems.append({"path": INPUT_MANIFEST_REL,
                         "class": "manifest字段缺失",
                         "detail": "顶层须为对象且含 files 对象"})
        return None, problems
    return manifest, problems


def validate_input_manifest(files, groups, tile_relpaths=()):
    """校验冻结 manifest 必需路径集合完整性（R6 补强，2026-12-14 复审）：
    必需 = stitch + 每组 v2 PNG/v2 JSON/v1 真值 JSON + 用到的源渲染图；
    缺项、多余项、字段缺失/类型错误都报问题，防清单自身不完整被误判通过。"""
    problems = []
    if not isinstance(files, dict):
        return [{"path": INPUT_MANIFEST_REL, "class": "manifest字段缺失",
                 "detail": "files 不是对象"}]
    required = {"qa/stitch_pilot/stitch_result_65tiles.json"}
    for gid in groups:
        required.update(group_input_relpaths(gid))
    required.update(tile_relpaths)
    for rel in sorted(required - set(files)):
        problems.append({"path": rel, "class": "manifest缺必需项"})
    for rel in sorted(set(files) - required):
        problems.append({"path": rel, "class": "manifest多余项"})
    for rel, exp in sorted(files.items()):
        if not isinstance(exp, dict) or "bytes" not in exp or "sha256" not in exp:
            problems.append({"path": rel, "class": "manifest字段缺失",
                             "detail": "每项须含 bytes 与 sha256"})
            continue
        if not isinstance(exp["bytes"], int) or isinstance(exp["bytes"], bool) \
                or exp["bytes"] < 0:
            problems.append({"path": rel, "class": "manifest字段错误",
                             "detail": "bytes 须为非负整数"})
        sha = exp["sha256"]
        if not isinstance(sha, str) or len(sha) != 64 or \
                any(c not in "0123456789abcdef" for c in sha):
            problems.append({"path": rel, "class": "manifest字段错误",
                             "detail": "sha256 须为 64 位小写十六进制（与 sha256_file 输出一致）"})
    return problems


FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def font(size, bold=False):
    for p in ((FONT_BOLD if bold else FONT_REG), FONT_FALLBACK):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


def hex_rgb(s):
    s = s.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def decimate(pts, cap=500):
    """与 code/make_conflict_evidence_cards.py 的 decimate 同款。"""
    if len(pts) <= cap:
        return [(float(x), float(y)) for x, y in pts]
    step = math.ceil(len(pts) / cap)
    out = [(float(x), float(y)) for x, y in pts[::step]]
    if out[-1] != (float(pts[-1][0]), float(pts[-1][1])):
        out.append((float(pts[-1][0]), float(pts[-1][1])))
    return out


def short_bx(full_id):
    return full_id.split(":")[-1] if full_id else None


# ---------------- 折线几何（图纸坐标，y 向上） ----------------

def polyline(points):
    return np.asarray(points, dtype=float).reshape(-1, 2)


def point_to_polyline_dist(p, pl):
    """点到折线的最短距离（逐段点到线段距离），返回（距离， 最近段中点参数）。"""
    p = np.asarray(p, dtype=float)
    a = pl[:-1]
    b = pl[1:]
    ab = b - a
    denom = np.einsum("ij,ij->i", ab, ab)
    denom = np.where(denom == 0, 1.0, denom)
    t = np.einsum("ij,ij->i", p - a, ab) / denom
    t = np.clip(t, 0.0, 1.0)
    closest = a + t[:, None] * ab
    d = np.linalg.norm(closest - p, axis=1)
    i = int(np.argmin(d))
    return float(d[i]), float(t[i]), closest[i]


def polyline_to_polyline_min_dist(pl_a, pl_b, window=None):
    """A 的采样点到 B 折线的最短距离（窗口内点才计），返回（min, mean, n）。"""
    pts = pl_a
    if window is not None:
        x1, y1, x2, y2 = window
        m = (pts[:, 0] >= x1) & (pts[:, 0] <= x2) & (pts[:, 1] >= y1) & (pts[:, 1] <= y2)
        pts = pts[m]
    if len(pts) == 0:
        return None, None, 0
    ds = [point_to_polyline_dist(p, pl_b)[0] for p in pts]
    ds = np.asarray(ds)
    return float(ds.min()), float(ds.mean()), int(len(ds))


def tangent_angle_deg(pl, centre, radius_units=15.0, min_points=3):
    """折线在 centre 附近（radius_units 内，不足则取最近 10 点）的 PCA 切线方向角。
    图纸角：+x 为 0°，逆时针为正；无向（模 180°）。返回 (角, 采样点数, 拟合残差均方根)。"""
    d = np.linalg.norm(pl - np.asarray(centre, dtype=float), axis=1)
    sel = pl[d <= radius_units]
    if len(sel) < min_points:
        sel = pl[np.argsort(d)[:10]]
    if len(sel) < 2:
        return None, int(len(sel)), None
    c = sel - sel.mean(axis=0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    v = vt[0]
    ang = math.degrees(math.atan2(v[1], v[0])) % 180.0
    resid = np.sqrt(np.mean((c @ vt[1]) ** 2))
    return float(ang), int(len(sel)), float(resid)


def angle_diff_deg(a, b):
    """无向直线夹角 0..90°。"""
    if a is None or b is None:
        return None
    d = abs((a - b) % 180.0)
    return float(min(d, 180.0 - d))


def clip_polyline_to_window(pl, window):
    """把折线逐段裁剪到窗口，返回窗口内片段列表（每片段为点数组）。
    折线离开窗口再进入时断成多个片段，禁止跨窗口外路径直接连线（R4）。"""
    if window is None:
        return [np.asarray(pl, dtype=float)] if len(pl) else []
    x1, y1, x2, y2 = window
    frags, cur = [], []
    for a, b in zip(pl[:-1], pl[1:]):
        a = np.asarray(a, dtype=float)
        b = np.asarray(b, dtype=float)
        d = b - a
        t0, t1 = 0.0, 1.0
        ok = True
        for p_, q_ in ((-d[0], a[0] - x1), (d[0], x2 - a[0]),
                       (-d[1], a[1] - y1), (d[1], y2 - a[1])):
            if abs(p_) < 1e-12:
                if q_ < 0:
                    ok = False
                    break
            else:
                r = q_ / p_
                if p_ < 0:
                    t0 = max(t0, r)
                else:
                    t1 = min(t1, r)
                if t0 > t1:
                    ok = False
                    break
        if not ok:
            if len(cur) >= 2:
                frags.append(np.asarray(cur))
            cur = []
            continue
        pa, pb = a + t0 * d, a + t1 * d
        if not cur or np.linalg.norm(cur[-1] - pa) > 1e-9:
            if len(cur) >= 2:
                frags.append(np.asarray(cur))
            cur = [pa]
        cur.append(pb)
        if t1 < 1.0:  # 本段在窗口边界结束，下一段另起片段
            if len(cur) >= 2:
                frags.append(np.asarray(cur))
            cur = []
    if len(cur) >= 2:
        frags.append(np.asarray(cur))
    return frags


def weighted_interval_samples(frags, step=0.05):
    """把片段按弧长切成长度 <=step 的区间，返回 (区间中点, 区间弧长权重, 总弧长)。
    每段等分 ceil(L/step) 个区间，权重之和严格等于总弧长；短片段与
    不足步长的尾区间按其真实弧长加权，不与完整步长样本等权（R4 复审）。"""
    pts, weights, total = [], [], 0.0
    for frag in frags:
        seg = np.linalg.norm(np.diff(frag, axis=0), axis=1)
        for i, L in enumerate(seg):
            if L <= 0:
                continue
            total += float(L)
            n = max(1, int(math.ceil(L / step)))
            w = L / n
            for k in range(n):
                t = (k + 0.5) / n
                pts.append(frag[i] + (frag[i + 1] - frag[i]) * t)
                weights.append(w)
    return (np.asarray(pts) if pts else np.zeros((0, 2)),
            np.asarray(weights, dtype=float), total)


def resample_fragments(frags, step=0.05):
    """兼容旧调用：返回 (区间中点数组, 总弧长)。加权口径见
    weighted_interval_samples。"""
    pts, _w, total = weighted_interval_samples(frags, step)
    return pts, total


def dist_to_fragments(p, frags):
    """点到片段集合的最短距离（逐片段点到折线）；无片段返回 inf。
    单点片段按点距计。"""
    best = math.inf
    for frag in frags:
        if len(frag) == 1:
            best = min(best, float(np.linalg.norm(np.asarray(p) - frag[0])))
        elif len(frag) >= 2:
            best = min(best, point_to_polyline_dist(p, frag)[0])
    return best


def weighted_percentile(values, weights, q):
    """弧长加权分位数（q=0..100）：按值排序后取累计权重达 q% 的值。"""
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if len(values) == 0 or weights.sum() <= 0:
        return None
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cutoff = np.cumsum(w) - 0.5 * w
    cutoff /= w.sum()
    return float(np.interp(q / 100.0, cutoff, v))


def coverage_fraction(pl_short, pl_long, tol_units=0.5, window=None):
    """窗口内折线弧长中有多大比例落在另一折线 tol 内（R4：弧长口径）。
    两条弧都逐段裁剪到同一窗口（保留断开片段，窗口外线段不提供覆盖
    证据），短弧按区间中点采样并以区间弧长加权；不再按原始采样点数计。
    返回 (覆盖率, 区间数, 窗口内弧长_单位)。"""
    frags = clip_polyline_to_window(pl_short, window)
    pts, weights, length = weighted_interval_samples(frags)
    if length <= 0 or len(pts) == 0:
        return None, 0, 0.0
    # 长弧同步裁剪到同一窗口：窗口外线段不得提供覆盖证据（R4 复审）。
    long_frags = clip_polyline_to_window(pl_long, window)
    if not long_frags:
        return 0.0, int(len(pts)), float(length)
    ds = np.asarray([dist_to_fragments(p, long_frags) for p in pts])
    covered = float(weights[ds <= tol_units].sum())
    return covered / length, int(len(pts)), float(length)


def tangent_of_points(pts):
    """点集的 PCA 切线方向角（图纸角，模 180°）；不足 2 点返回 None。"""
    pts = np.asarray(pts, dtype=float)
    if len(pts) < 2:
        return None
    c = pts - pts.mean(axis=0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    v = vt[0]
    return float(math.degrees(math.atan2(v[1], v[0])) % 180.0)


def continuation_collinearity(pl_attached, pa, pl_candidate, focus, radius_in=5.0,
                              radius_out=10.0):
    """接续共线性（参考量，不作 verdict 依据）：附着弧 GA_a 在附着点 pa 附近的
    进入方向（指向焦点），与候选弧在焦点顺延侧（进入方向同侧、5~10 单位环带内）
    的离开方向之夹角（0~90°）。环带取窄，避免弧在焦点外拐弯后把弯段算进来；
    弧在焦点外 10 单位内就拐弯时本量不可信（leaving_sample_points 会很小）。
    0°=笔直接续。返回 (夹角°, 进入方向角°, 离开方向角°, 离开段采样点数)。"""
    pa = np.asarray(pa, dtype=float)
    focus = np.asarray(focus, dtype=float)
    d_a = np.linalg.norm(pl_attached - pa, axis=1)
    near_a = pl_attached[d_a <= radius_in]
    if len(near_a) < 3:
        near_a = pl_attached[np.argsort(d_a)[:6]]
    if len(near_a) < 2:
        return None, None, None, 0
    ang_in = tangent_of_points(near_a)
    if ang_in is None:
        return None, None, None, 0
    u = np.array([math.cos(math.radians(ang_in)), math.sin(math.radians(ang_in))])
    # 进入方向：从弧身指向附着点（即指向焦点一侧）
    if np.dot(u, pa - near_a.mean(axis=0)) < 0:
        u = -u
    ang_in_oriented = math.degrees(math.atan2(u[1], u[0])) % 360.0
    d_c = np.linalg.norm(pl_candidate - focus, axis=1)
    side = (pl_candidate - focus) @ u
    # 顺延侧：进入方向同侧（side>0），即弧穿过焦点后的延续方向
    sel = pl_candidate[(d_c >= radius_in) & (d_c <= radius_out) & (side > 0)]
    if len(sel) < 3:
        return None, round(ang_in_oriented, 1), None, int(len(sel))
    ang_out = tangent_of_points(sel)
    if ang_out is None:
        return None, round(ang_in_oriented, 1), None, int(len(sel))
    diff = angle_diff_deg(ang_in, ang_out)
    return round(diff, 1), round(ang_in_oriented, 1), round(ang_out, 1), int(len(sel))


# ---------------- 标签放置复算（与生成器 _LabelPlacer 同款） ----------------

class LabelPlacer:
    """复算证据卡焦点面板的标签放置：环递增半径 × 8 方向逐档试放。"""
    RADII = (36, 62, 90, 120, 155, 195, 240, 290, 350, 420, 500)
    ANGLES = tuple(math.pi * k / 4 for k in range(8))

    def __init__(self, panel_w, panel_h):
        self.w, self.h = panel_w, panel_h
        self.placed = []
        self.boxes = []  # (text, color, (x, y, w, h), anchor_xy)

    def place(self, xy, tw, th):
        px, py = xy
        pad = 6
        for r in self.RADII:
            for a in self.ANGLES:
                ox = int(round(r * math.cos(a)))
                oy = int(round(r * math.sin(a)))
                x = px + ox - tw // 2
                y = py + oy - th // 2
                x = max(2, min(x, self.w - tw - 4))
                y = max(2, min(y, self.h - th - 4))
                box = (x - pad, y - pad, x + tw + pad, y + th + pad)
                if any(not (box[2] < o[0] or box[0] > o[2]
                            or box[3] < o[1] or box[1] > o[3])
                       for o in self.placed):
                    continue
                self.placed.append(box)
                return x, y
        x = max(2, min(px + 14, self.w - tw - 4))
        y = max(2, min(py - 30, self.h - th - 4))
        self.placed.append((x - pad, y - pad, x + tw + pad, y + th + pad))
        return x, y

    def add(self, draw_scratch, anchor_xy, text, fnt, color):
        bbox = draw_scratch.textbbox((0, 0), text, font=fnt)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x, y = self.place(anchor_xy, w, h)
        # flush 时矩形外扩 3px：[x-3, y-3, x+w+3, y+h+3]
        self.boxes.append((text, color, (x - 3, y - 3, x + w + 3, y + h + 3), anchor_xy))
        return (x, y, w, h)

    def add_fixed(self, draw_scratch, xy, text, fnt, color):
        """无 placer 的立即绘制标签（如块名、图例）。"""
        bbox = draw_scratch.textbbox((0, 0), text, font=fnt)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x, y = xy
        self.boxes.append((text, color, (x - 3, y - 3, x + w + 3, y + h + 3), xy))
        return (x, y, w, h)


# ---------------- 源块渲染图拼接与像素测量 ----------------

def load_tile_render(tile):
    """读一块源渲染图（RGBA 3200x2400），转白底 RGB 灰度。返回 (gray, bbox)。"""
    path = ROOT / "qa" / "tiles" / tile / ("%s_full_8px.png" % tile)
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    rgb = np.asarray(Image.alpha_composite(bg, im).convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return gray


def stitch_window_canvas(tiles, tile_bbox, win):
    """把相关块渲染图按图纸坐标拼成窗口画布（白底灰度图）。
    返回 (canvas_gray, (x1, y1, x2, y2))；画布像素 = (x-x1)*8, (y2-y)*8。"""
    x1, y1, x2, y2 = [float(v) for v in win]
    w = int(round((x2 - x1) * PPU))
    h = int(round((y2 - y1) * PPU))
    canvas = np.full((h, w), 255, dtype=np.uint8)
    for tile in tiles:
        tb = tile_bbox[tile]
        gray = load_tile_render(tile)
        # 渲染图像素：px=(x-tb0)*8, py=(tb3-y)*8
        cx1, cy1 = max(x1, tb[0]), max(y1, tb[1])
        cx2, cy2 = min(x2, tb[2]), min(y2, tb[3])
        if cx2 <= cx1 or cy2 <= cy1:
            continue
        src_l = int(round((cx1 - tb[0]) * PPU))
        src_u = int(round((tb[3] - cy2) * PPU))
        src_r = int(round((cx2 - tb[0]) * PPU))
        src_d = int(round((tb[3] - cy1) * PPU))
        dst_l = int(round((cx1 - x1) * PPU))
        dst_u = int(round((y2 - cy2) * PPU))
        dst_r = dst_l + (src_r - src_l)
        dst_d = dst_u + (src_d - src_u)
        canvas[dst_u:dst_d, dst_l:dst_r] = np.minimum(
            canvas[dst_u:dst_d, dst_l:dst_r], gray[src_u:src_d, src_l:src_r])
    return canvas, (x1, y1, x2, y2)


def source_ink_radial_clusters(ink_dilated, cx, cy, radius_px):
    """在 (cx, cy) 周围半径 radius_px 的圆上采样墨迹，返回源图墨迹径向簇（非导线方向，R5）。
    每簇：{中心角（面板角，+x 为 0°、顺时针为正）, 宽度°， 采样点数}。
    面板角转图纸角 = 取相反数。"""
    n = 720
    angs = np.linspace(0, 2 * np.pi, n, endpoint=False)
    xs = np.round(cx + radius_px * np.cos(angs)).astype(int)
    ys = np.round(cy + radius_px * np.sin(angs)).astype(int)
    h, w = ink_dilated.shape
    valid = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
    hit = np.zeros(n, dtype=bool)
    hit[valid] = ink_dilated[ys[valid], xs[valid]] > 0
    # 圆周聚类：间隙 <= 10°（20 个采样点）合并；簇宽 < 3° 视为噪声丢弃
    idx = np.where(hit)[0]
    clusters = []
    if len(idx):
        # 断环处理：把索引按圆周切开
        breaks = np.where(np.diff(idx) > 20)[0]
        groups = np.split(idx, breaks + 1)
        # 首尾若在圆周上相连则合并
        if len(groups) > 1 and groups[0][0] == 0 and groups[-1][-1] == n - 1:
            groups[0] = np.concatenate([groups[-1] - n, groups[0]])
            groups = groups[:-1]
        for g in groups:
            width_deg = (g[-1] - g[0]) * 360.0 / n
            if width_deg < 3.0:
                continue
            centre = float(np.mean(g)) * 360.0 / n % 360.0
            clusters.append({"panel_angle_deg": round(centre, 1),
                             "drawing_angle_deg": round((-centre) % 360.0, 1),
                             "width_deg": round(float(width_deg), 1),
                             "samples": int(len(g))})
    return clusters


def measure_pixels(canvas, win, focus_pts):
    """窗口画布上的像素测量：焦点最近墨迹、源图墨迹径向簇。
    墨迹 = 源图全部灰度<128 像素（含文字/连接器轮廓/标注/表格线），
    径向簇数只是局部图像复杂度提示，不是导线入射方向数（R5）。"""
    x1, y1, x2, y2 = win
    ink = (canvas < 128).astype(np.uint8)
    ink_dil = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    dist = cv2.distanceTransform(1 - ink, cv2.DIST_L2, 5)
    out = {"ink_pixels": int(ink.sum()),
           "ink_fraction": round(float(ink.mean()), 6),
           "canvas_px": [int(canvas.shape[1]), int(canvas.shape[0])],
           "focus": []}
    # 焦点去重（0.01 单位内算同点）
    uniq = []
    for p in focus_pts:
        if not any(abs(p[0] - q[0]) < 0.01 and abs(p[1] - q[1]) < 0.01 for q in uniq):
            uniq.append(p)
    for p in uniq:
        cx = (p[0] - x1) * PPU
        cy = (y2 - p[1]) * PPU
        ix, iy = int(round(cx)), int(round(cy))
        if 0 <= ix < canvas.shape[1] and 0 <= iy < canvas.shape[0]:
            nearest_px = float(dist[iy, ix])
        else:
            nearest_px = None
        radial = {}
        for r in RADIAL_RADII_PX:
            radial[str(r)] = source_ink_radial_clusters(ink_dil, cx, cy, r)
        out["focus"].append({
            "point_drawing": [round(float(p[0]), 3), round(float(p[1]), 3)],
            "point_canvas_px": [round(float(cx), 1), round(float(cy), 1)],
            "nearest_ink_px": (round(nearest_px, 2) if nearest_px is not None else None),
            "nearest_ink_units": (round(nearest_px / PPU, 3) if nearest_px is not None else None),
            "source_ink_radial_clusters_by_radius_px": radial,
        })
    return out


# ---------------- 证据卡焦点面板定位与标签遮挡复算 ----------------

def focus_window_from_points(focus_pts):
    xs = [p[0] for p in focus_pts]
    ys = [p[1] for p in focus_pts]
    x1, x2 = min(xs) - FOCUS_MARGIN, max(xs) + FOCUS_MARGIN
    y1, y2 = min(ys) - FOCUS_MARGIN, max(ys) + FOCUS_MARGIN
    if x2 - x1 < FOCUS_MIN_SPAN:
        cx = (x1 + x2) / 2
        x1, x2 = cx - FOCUS_MIN_SPAN / 2, cx + FOCUS_MIN_SPAN / 2
    if y2 - y1 < FOCUS_MIN_SPAN:
        cy = (y1 + y2) / 2
        y1, y2 = cy - FOCUS_MIN_SPAN / 2, cy + FOCUS_MIN_SPAN / 2
    return (x1, y1, x2, y2)


def detect_grid_panels(card_bgr):
    """在证据卡上找 #EEEEEE 网格面板：返回按 y 排序的 [(x0,y0,x1,y1)]。
    示意图②与焦点图③都有网格；裁剪图①是照片渲染、无此网格。"""
    grid = np.all(card_bgr == np.array([238, 238, 238], dtype=np.uint8), axis=2)
    # 纵向网格线贯穿面板高度：每行有数根纵线即属面板行；横向线只有 1px 高，
    # 不能用“行计数>100”找面板（旧阈值会漏检）。
    row_count = grid.sum(axis=1)
    rows = np.where(row_count >= 5)[0]
    bands = []
    if len(rows):
        breaks = np.where(np.diff(rows) > 10)[0]
        for g in np.split(rows, breaks + 1):
            if len(g) > 100:
                bands.append((int(g[0]), int(g[-1])))
    panels = []
    for y0, y1 in bands:
        sub = grid[y0:y1 + 1, :]
        col_count = sub.sum(axis=0)
        cols = np.where(col_count > 10)[0]
        if len(cols):
            panels.append((int(cols[0]), y0, int(cols[-1]), y1))
    return panels


def replicate_focus_labels(card_json, stitch, ga_map, tile_bbox):
    """复算焦点面板（③）的全部标签矩形（面板坐标）。
    顺序与生成器 schematic_panel 一致：块名（立即）→ GA 标注 → BX/VP/CE 标注
    （共用一个 placer）；图例框为固定矩形。返回 (boxes, panel_w, panel_h, fwin)。
    boxes: [(text, color_hex, (x0,y0,x1,y1), anchor_xy)]。"""
    focus_pts = [tuple(map(float, p)) for p in card_json["focus_points_drawing"]]
    fwin = focus_window_from_points(focus_pts)
    x1, y1, x2, y2 = fwin
    win = card_json["window_drawing"]
    schem_scale = PANEL_W_MAX / (win[2] - win[0])
    scale = min(PANEL_W_MAX / (x2 - x1), FOCUS_MAX_H / (y2 - y1))
    panel_w = max(1, int(round((x2 - x1) * scale)))
    panel_h = int(round(panel_w * (y2 - y1) / (x2 - x1)))

    def xf(p):
        return ((p[0] - x1) * scale, (y2 - p[1]) * scale)

    scratch = Image.new("RGB", (10, 10))
    sd = ImageDraw.Draw(scratch)
    f_small, f_mid = font(24), font(26)
    placer = LabelPlacer(panel_w, panel_h)
    boxes = []
    tiles = [t["tile"] for t in card_json["tiles"]]
    # 块名（立即绘制，不进 placer；add_fixed 内部已登记矩形，只调用不追加返回值）
    for tile in tiles:
        tb = tile_bbox[tile]
        a = xf((tb[0], tb[3]))
        placer.add_fixed(sd, (a[0] + 6, a[1] + 6), tile, f_mid, "#1F77B4")
    # GA 标注
    gas = []
    att = card_json.get("attachment", {}) or {}
    if att.get("global_arc_id"):
        gas.append(att["global_arc_id"])
    for ce in card_json["continuation_edges"]:
        for k in ("global_arc_a", "global_arc_b"):
            if ce.get(k) and ce[k] not in gas:
                gas.append(ce[k])
    for i, gid in enumerate(gas):
        pts = ga_map.get(gid) or []
        if not pts:
            continue
        inside = [p for p in decimate(pts)
                  if x1 <= p[0] <= x2 and y1 <= p[1] <= y2]
        if inside:
            mid = inside[len(inside) // 2]
            placer.add(sd, xf(mid), gid, f_mid, GA_COLORS[i % len(GA_COLORS)])
    # BX / VP / CE 标注（与 _draw_markers 同顺序）
    bx_tangent = {b["bx_id"]: b.get("tangent_drawing")
                  for b in card_json.get("bx_list", [])}
    ce_by_id = {c["continuation_id"]: c for c in card_json["continuation_edges"]}
    for bx in card_json.get("bx_list", []):
        if bx.get("point_drawing"):
            placer.add(sd, xf(bx["point_drawing"]), short_bx(bx["bx_id"]),
                       f_small, "#B25A00")
    for ce in card_json["continuation_edges"]:
        vp = ce.get("bx_b_virtual_point")
        if vp:
            placer.add(sd, xf(vp), "VP:" + ce["continuation_id"], f_small, "#9467BD")
    for i, cid in enumerate(card_json["continuation_edges"] and
                            [c["continuation_id"] for c in card_json["continuation_edges"]]):
        ce = ce_by_id[cid]
        col = CE_COLORS[i % len(CE_COLORS)]
        pa = (ce.get("attachment_a_global") or {}).get("point_drawing")
        pb = (ce.get("attachment_b_global") or {}).get("point_drawing")
        if pa and pb:
            a_xy, b_xy = xf(pa), xf(pb)
            dist = math.hypot(b_xy[0] - a_xy[0], b_xy[1] - a_xy[1])
            if dist < 6:
                tang = bx_tangent.get(ce.get("bx_a"))
                ux, uy = (0.0, -1.0)
                if tang:
                    n = math.hypot(tang[0], tang[1]) or 1.0
                    ux, uy = tang[0] / n, -tang[1] / n
                tip = (a_xy[0] + ux * 46, a_xy[1] + uy * 46)
                placer.add(sd, tip, cid, f_small, col)
            else:
                mx, my = (a_xy[0] + b_xy[0]) / 2, (a_xy[1] + b_xy[1]) / 2
                placer.add(sd, (mx, my), cid, f_small, col)
    boxes.extend(placer.boxes)
    # 图例框（固定矩形，面板底部）
    ly = panel_h - 2 * 30 - 8
    boxes.append(("图例", "#000000", (8, ly - 6, panel_w - 8, panel_h - 8), (8, ly)))
    return boxes, panel_w, panel_h, fwin, scale, schem_scale


def locate_focus_panel_layout(card_json, group, tile_bbox):
    """按生成器 build_card 的版式算术复算焦点面板在卡图上的位置。
    （标题行模板匹配在实测中分数过低不可靠，改用版式算术 + 网格像素核验。）
    返回 (x0, y0, pw, ph, grid_pixels_in_bbox)。"""
    import make_conflict_evidence_cards as gen
    gid = card_json["conflict_group_id"]
    win = card_json["window_drawing"]
    att = card_json.get("attachment", {}) or {}
    uniq_focus = []
    for p in card_json["focus_points_drawing"]:
        key = (round(p[0], 3), round(p[1], 3))
        if key not in uniq_focus:
            uniq_focus.append(key)
    focus_txt = "焦点 " + "; ".join("(%.3f, %.3f)" % p for p in uniq_focus)
    header_lines = [
        "%s  全局弧 %s  附着 %s %s" % (gid, att.get("global_arc_id"),
                                     att.get("attach_kind"), att.get("end")),
        "块对 " + "；".join("%s↔%s" % tuple(p) for p in group.get("tile_pairs", [])),
        "候选 " + "、".join(group.get("continuation_ids", [])) +
        "   |   BX " + "、".join(gen.short_bx(b) or "?" for b in group.get("bx_ids", [])),
        "裁决 " + str(group.get("decision")),
        "理由 " + str(group.get("reason")),
        focus_txt,
        "窗口图纸坐标 [%.1f, %.1f, %.1f, %.1f]（焦点外扩 %.0f 单位/侧）" % (
            win[0], win[1], win[2], win[3], 60.0),
    ]
    scratch = Image.new("RGB", (10, 10))
    sd = ImageDraw.Draw(scratch)
    f_body = gen.font(28)
    wrapped = []
    for line in header_lines:
        wrapped.extend(gen.wrap(sd, line, f_body, CARD_W - 2 * CARD_MARGIN))
    tiles = [t["tile"] for t in card_json["tiles"]]
    cols = 2 if len(tiles) > 1 else 1
    panel_w_c = (CARD_W - 2 * CARD_MARGIN - (cols - 1) * 20) // cols
    crop_h = 0
    for t in tiles:
        tb = tile_bbox[t]
        cx1, cy1 = max(win[0], tb[0]), max(win[1], tb[1])
        cx2, cy2 = min(win[2], tb[2]), min(win[3], tb[3])
        cw = (cx2 - cx1) * PPU
        ch = (cy2 - cy1) * PPU
        disp_h = max(1, int(round(ch * (panel_w_c / cw)))) if cw > 0 else 1
        crop_h = max(crop_h, disp_h)
    grid_rows = (len(tiles) + cols - 1) // cols
    crops_h = grid_rows * (44 + crop_h) + (grid_rows - 1) * 20
    schem_h = int(round(PANEL_W_MAX * (win[3] - win[1]) / (win[2] - win[0])))
    # y 累加（与 build_card 一致）
    y = 20 + 66 + 40 * (len(wrapped) - 1) + 10 + 20 + 50
    y += crops_h + 20 + 50
    y += schem_h + 20 + 50
    focus_y = y
    # 焦点面板尺寸（与 replicate_focus_labels 同公式，此处直接算）
    focus_pts = [tuple(map(float, p)) for p in card_json["focus_points_drawing"]]
    fwin = focus_window_from_points(focus_pts)
    fx1, fy1, fx2, fy2 = fwin
    schem_scale = PANEL_W_MAX / (win[2] - win[0])
    scale = min(PANEL_W_MAX / (fx2 - fx1), FOCUS_MAX_H / (fy2 - fy1))
    pw = max(1, int(round((fx2 - fx1) * scale)))
    ph = int(round(pw * (fy2 - fy1) / (fx2 - fx1)))
    fx0 = CARD_MARGIN + (PANEL_W_MAX - pw) // 2
    return fx0, focus_y, pw, ph


def measure_label_occlusion(card_bgr, panel_origin, boxes, focus_pts, fwin, scale,
                            panel_size=None):
    """焦点面板内标签对焦点的遮挡：焦点圆盘（r=10 面板 px，含 BX 菱形与绿圈）
    有多少采样点落在任一标签矩形内；焦点中心是否在标签内。
    panel_origin 为面板左上角在卡图上的坐标（由版式算术定位）；
    为 None 时只用复算矩形算遮挡，不做卡图边框核验（replication_verified=False）。
    有 origin 时用卡图实际边框像素核验复算的标签矩形（边框颜色匹配率）；
    边框采样用 3x3 邻域容差（复算矩形与卡图边框位置差约 1-2px，系字体度量
    取整所致，逐像素比对会误判）。屏外标签（块名锚点在焦点窗外，生成器同样
    画在屏外）不计入标签总数，另记 off_panel_labels。"""
    if panel_origin is not None:
        x0, y0 = panel_origin
    else:
        x0, y0 = 0, 0
    fx1, fy1, fx2, fy2 = fwin

    def xf(p):
        return ((p[0] - fx1) * scale, (fy2 - p[1]) * scale)

    # 屏内标签（与面板矩形相交者）；屏外者（块名）另计，不参与遮挡与核验
    pw, ph = panel_size if panel_size else (None, None)
    in_panel, off_panel = [], []
    for b in boxes:
        (bx0, by0, bx1, by1) = b[2]
        if pw is not None and (bx1 < 0 or by1 < 0 or bx0 > pw or by0 > ph):
            off_panel.append(b)
        else:
            in_panel.append(b)
    boxes = in_panel
    # 去重焦点
    uniq = []
    for p in focus_pts:
        if not any(abs(p[0] - q[0]) < 0.01 and abs(p[1] - q[1]) < 0.01 for q in uniq):
            uniq.append(p)
    per_focus = []
    covering = []
    for p in uniq:
        px, py = xf(p)
        # 圆盘采样：r<=10 的整数格点
        pts = [(px + dx, py + dy) for dx in range(-10, 11) for dy in range(-10, 11)
               if dx * dx + dy * dy <= 100]
        inside = 0
        hit_boxes = set()
        for (qx, qy) in pts:
            for bi, (text, color, (bx0, by0, bx1, by1), _a) in enumerate(boxes):
                if bx0 <= qx <= bx1 and by0 <= qy <= by1:
                    inside += 1
                    hit_boxes.add(bi)
                    break
        centre_in = [boxes[bi][0] for bi in range(len(boxes))
                     if boxes[bi][2][0] <= px <= boxes[bi][2][2]
                     and boxes[bi][2][1] <= py <= boxes[bi][2][3]]
        per_focus.append({
            "point_drawing": [round(float(p[0]), 3), round(float(p[1]), 3)],
            "point_panel_px": [round(float(px), 1), round(float(py), 1)],
            "disc_samples": len(pts),
            "disc_covered_by_label": inside,
            "disc_occlusion_fraction": round(inside / max(1, len(pts)), 3),
            "centre_inside_labels": centre_in,
            "covering_label_texts": sorted({boxes[bi][0] for bi in hit_boxes}),
        })
        covering.extend(sorted({boxes[bi][0] for bi in hit_boxes}))
    # 边框核验：对每个复算标签矩形，采样其 4 条边，看卡图上对应像素与轮廓色是否接近；
    # 用 3x3 邻域容差（颜色掩膜先膨胀 1px），容忍复算矩形与卡图边框约 1-2px 的位置差。
    border_scores = []
    if panel_origin is not None:
        card_rgb = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2RGB).astype(int)
        h, w, _ = card_rgb.shape
        for (text, color, (bx0, by0, bx1, by1), _a) in boxes:
            if text == "图例":
                continue
            target = np.array(hex_rgb(color), dtype=int)
            # 只裁标签框外扩 4px 的小区域算颜色掩膜（全图算太慢），再膨胀 1px 容差
            cx0 = max(0, x0 + int(bx0) - 4)
            cy0 = max(0, y0 + int(by0) - 4)
            cx1 = min(w, x0 + int(bx1) + 5)
            cy1 = min(h, y0 + int(by1) + 5)
            if cx1 <= cx0 or cy1 <= cy0:
                continue
            crop = card_rgb[cy0:cy1, cx0:cx1]
            dist = np.linalg.norm(crop - target, axis=2)
            mask = (dist < 60).astype(np.uint8)
            mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
            edge = []
            for xx in range(int(bx0), int(bx1) + 1, 4):
                edge.append((xx, int(by0)))
                edge.append((xx, int(by1)))
            for yy in range(int(by0), int(by1) + 1, 4):
                edge.append((int(bx0), yy))
                edge.append((int(bx1), yy))
            ok, tot = 0, 0
            for (ex, ey) in edge:
                cx, cy = x0 + ex, y0 + ey
                if 0 <= cx < w and 0 <= cy < h:
                    tot += 1
                    if mask[cy - cy0, cx - cx0]:
                        ok += 1
            if tot:
                border_scores.append(round(ok / tot, 3))
    mean_border = round(float(np.mean(border_scores)), 3) if border_scores else None
    return {
        "n_label_boxes": len(boxes),
        "n_off_panel_labels": len(off_panel),
        "off_panel_labels": [b[0] for b in off_panel],
        "labels_covering_focus_disc": sorted(set(covering)),
        "per_focus": per_focus,
        "label_border_match_mean": mean_border,
        "label_border_match_n": len(border_scores),
        "replication_verified": bool(mean_border is not None and mean_border >= 0.35),
    }


# ---------------- 逐组分析 ----------------

def analyze_group(gid, ga_map, ce_map, tile_bbox, out_dir, group=None,
                  expected_inputs=None):
    card_png = CARDS_DIR / ("%s_evidence.png" % gid)
    card_json_path = CARDS_DIR / ("%s_evidence.json" % gid)
    truth_json_path = TRUTH_DIR / ("%s_evidence.json" % gid)
    res = {"group": gid, "status": "完成", "fail_class": None, "fail_reason": None}
    # ---- R6 输入哈希门禁（冻结 manifest 逐项比对，不符停本组） ----
    if expected_inputs is not None:
        problems = verify_frozen_inputs(expected_inputs, ROOT,
                                        group_input_relpaths(gid))
        res["input_hash_gate"] = {"problems": problems,
                                  "passed": not problems}
        if problems:
            res.update(status="未跑成", fail_class="输入哈希门禁未过",
                       fail_reason="冻结 manifest 比对不符：%s" % problems)
            return res
    # ---- A. 输入完整性 ----
    integ = {}
    for label, path in (("png", card_png), ("json", card_json_path),
                        ("truth_json", truth_json_path)):
        if not path.exists():
            res.update(status="未跑成", fail_class="下载失败",
                       fail_reason="%s 缺失：%s" % (label, path))
            return res
        integ[label] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    try:
        with Image.open(card_png) as im:
            integ["png"].update({"size_px": list(im.size), "mode": im.mode,
                                "decode": "ok"})
    except Exception as e:  # noqa: BLE001
        res.update(status="未跑成", fail_class="图片解码失败", fail_reason=str(e))
        return res
    try:
        card = json.loads(card_json_path.read_text(encoding="utf-8"))
        truth_card = json.loads(truth_json_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        res.update(status="未跑成", fail_class="图片解码失败", fail_reason=str(e))
        return res
    # manual_truth 以 v1 集（已写回标注）为准；v2 集自身的 manual_truth 应为未标注，
    # 此处一并记录作交叉核对；下游对照统一用 v1 的 manual_truth。
    mt = truth_card.get("manual_truth") or {}
    integ["manual_truth_source"] = "v1 truth_json"
    integ["v2_own_manual_truth_verdict"] = (card.get("manual_truth") or {}).get("verdict")
    card["manual_truth"] = mt
    integ["manual_truth"] = {
        "verdict": mt.get("verdict"), "winner_ce": mt.get("winner_ce"),
        "duplicate_ces": mt.get("duplicate_ces"), "per_ce": mt.get("per_ce"),
        "confidence": mt.get("confidence"), "review_model": mt.get("review_model"),
        "review_round": mt.get("review_round"),
        "annotator": mt.get("annotator"),
    }
    integ["window_drawing"] = card.get("window_drawing")
    integ["n_continuation_edges"] = len(card.get("continuation_edges", []))
    integ["upstream_continuation_ids"] = (
        list(group.get("continuation_ids") or [])
        if group is not None else None)
    integ["n_tiles"] = len(card.get("tiles", []))
    res["integrity"] = integ

    focus_pts = [tuple(map(float, p)) for p in card["focus_points_drawing"]]
    win = tuple(float(v) for v in card["window_drawing"])
    tiles = [t["tile"] for t in card["tiles"]]
    focus_centroid = [round(float(np.mean([p[0] for p in focus_pts])), 3),
                      round(float(np.mean([p[1] for p in focus_pts])), 3)]
    res["focus_centroid_drawing"] = focus_centroid

    # ---- B. 折线几何复算（源自 stitch_result 全局弧折线，非抄 JSON） ----
    ce_meas = []
    for ce in card["continuation_edges"]:
        cid = ce["continuation_id"]
        m = {"continuation_id": cid, "kind": ce.get("kind"),
             "status": ce.get("status")}
        pa = (ce.get("attachment_a_global") or {}).get("point_drawing")
        pb = (ce.get("attachment_b_global") or {}).get("point_drawing")
        m["attachment_a_drawing"] = pa
        m["attachment_b_drawing"] = pb
        if pa and pb:
            d = float(np.linalg.norm(np.asarray(pa, float) - np.asarray(pb, float)))
            m["recomputed_dist_units"] = round(d, 4)
            m["recomputed_dist_px_8px_per_unit"] = round(d * PPU, 2)
        else:
            m["recomputed_dist_units"] = None
            m["recomputed_dist_px_8px_per_unit"] = None
        m["stored_dist_units"] = ce.get("dist_units")
        # 量化口径：JSON 附着点坐标只保留到 1/8 单位（1 个渲染像素 = 0.125 单位），
        # 由此复算的间距与存值（全精度几何算出）之间允许 ±0.2 单位的量化差。
        if m["recomputed_dist_units"] is not None and ce.get("dist_units") is not None:
            m["dist_consistent_within_quantization_0p2"] = bool(
                abs(m["recomputed_dist_units"] - ce["dist_units"]) <= 0.2)
        else:
            m["dist_consistent_within_quantization_0p2"] = None
        pl_a = polyline(ga_map[ce["global_arc_a"]]) if ce.get("global_arc_a") in ga_map else None
        pl_b = polyline(ga_map[ce["global_arc_b"]]) if ce.get("global_arc_b") in ga_map else None
        if pl_a is not None and pl_b is not None:
            dmin, dmean, n = polyline_to_polyline_min_dist(pl_a, pl_b, window=win)
            m["inter_arc_min_dist_units_in_window"] = (round(dmin, 4) if dmin is not None else None)
            m["inter_arc_mean_dist_units_in_window"] = (round(dmean, 4) if dmean is not None else None)
            m["inter_arc_min_dist_px"] = (round(dmin * PPU, 2) if dmin is not None else None)
            # 焦点到两弧的最短距离
            fa = point_to_polyline_dist(focus_centroid, pl_a)[0]
            fb = point_to_polyline_dist(focus_centroid, pl_b)[0]
            m["focus_to_arc_a_units"] = round(fa, 3)
            m["focus_to_arc_b_units"] = round(fb, 3)
            m["focus_to_arc_a_px"] = round(fa * PPU, 2)
            m["focus_to_arc_b_px"] = round(fb * PPU, 2)
            # 弧切线复算：各弧在各自附着点附近 3 单位窗的局部 PCA 切线。
            # 注意：此估计方法与 JSON 存值（骨架切线估计）不同，两者对不上只记
            # 口径差异，不作为 verdict 依据；verdict 只用本脚本自洽的量。
            ta = tangent_angle_deg(pl_a, pa, radius_units=3.0)[0] if pa else None
            tb = tangent_angle_deg(pl_b, pb, radius_units=3.0)[0] if pb else None
            m["tangent_a_deg_drawing"] = (round(ta, 1) if ta is not None else None)
            m["tangent_b_deg_drawing"] = (round(tb, 1) if tb is not None else None)
            m["recomputed_arc_tangent_diff_deg"] = angle_diff_deg(ta, tb)
            m["stored_arc_tangent_diff_deg"] = ce.get("arc_tangent_diff_deg")
            # 口径说明：本脚本用 3 单位窗局部 PCA 切线，JSON 存值用骨架切线估计，
            # 两者不一致只记口径差异，不作为 verdict 依据（verdict 只用本脚本自洽的量）。
            if m["recomputed_arc_tangent_diff_deg"] is not None and ce.get("arc_tangent_diff_deg") is not None:
                m["tangent_match_within_5deg"] = bool(abs(m["recomputed_arc_tangent_diff_deg"] - ce["arc_tangent_diff_deg"]) <= 5.0)
            else:
                m["tangent_match_within_5deg"] = None
            # 重叠覆盖率近似复算（容差 0.5 单位；定义与 JSON 的 cover_frac 不完全相同，仅作交叉核对）
            cov_b, nb, len_b = coverage_fraction(pl_b, pl_a, 0.5, window=win)
            cov_a, na, len_a = coverage_fraction(pl_a, pl_b, 0.5, window=win)
            # 接续共线性：GA_a 进入焦点方向 vs GA_b 在焦点另一侧的离开方向
            if pa:
                col, ang_in, ang_out, n_out = continuation_collinearity(
                    pl_a, pa, pl_b, focus_centroid)
                m["continuation_collinearity_deg"] = col
                m["incoming_direction_deg"] = ang_in
                m["leaving_direction_deg"] = ang_out
                m["leaving_sample_points"] = n_out
            m["recomputed_cover_frac_on_b_tol0p5"] = (round(cov_b, 3) if cov_b is not None else None)
            m["recomputed_cover_frac_on_a_tol0p5"] = (round(cov_a, 3) if cov_a is not None else None)
            rels = ((ce.get("curve_overlap") or {}).get("overlap_relations") or [])
            m["stored_cover_frac_on_a"] = rels[0].get("cover_frac_on_a") if rels else None
            m["stored_cover_frac_on_b"] = rels[0].get("cover_frac_on_b") if rels else None
            m["stored_bx_tangent_diff_deg"] = ce.get("bx_tangent_diff_deg")
        else:
            m["focus_to_arc_a_units"] = m["focus_to_arc_b_units"] = None
            m["recomputed_arc_tangent_diff_deg"] = None
            m["tangent_match"] = None
        ce_meas.append(m)
    res["continuation_edges_measured"] = ce_meas

    # ---- C. 源块渲染图像素测量 ----
    try:
        canvas, _ = stitch_window_canvas(tiles, tile_bbox, win)
        res["pixel_window"] = measure_pixels(canvas, win, focus_pts)
    except Exception as e:  # noqa: BLE001
        res["pixel_window"] = {"error": "未跑成：%s" % e}
        res["status"] = "未跑成"
        res["fail_class"] = "算法未检出"
        res["fail_reason"] = "窗口像素测量失败：%s" % e
        return res

    # CG008 加宽窗口（焦点外扩 180 单位/侧）：对侧更大范围走向
    if gid == "CG008":
        fc = focus_centroid
        wide_win = (fc[0] - WIDE_CONTEXT_UNITS, fc[1] - WIDE_CONTEXT_UNITS,
                    fc[0] + WIDE_CONTEXT_UNITS, fc[1] + WIDE_CONTEXT_UNITS)
        try:
            wcanvas, _ = stitch_window_canvas(tiles, tile_bbox, wide_win)
            wmeas = measure_pixels(wcanvas, wide_win, focus_pts)
            # 加大半径径向采样（40 / 80 单位）
            ink = (wcanvas < 128).astype(np.uint8)
            ink_dil = cv2.dilate(ink, np.ones((5, 5), np.uint8))
            x1, y1, x2, y2 = wide_win
            cx = (fc[0] - x1) * PPU
            cy = (y2 - fc[1]) * PPU
            for r in (320, 640):
                wmeas["focus"][0]["source_ink_radial_clusters_by_radius_px"][str(r)] = \
                    source_ink_radial_clusters(ink_dil, cx, cy, r)
            wmeas["window_drawing"] = [round(v, 3) for v in wide_win]
            res["pixel_wide_window_CG008"] = wmeas
        except Exception as e:  # noqa: BLE001
            res["pixel_wide_window_CG008"] = {"error": "未跑成：%s" % e}

    # ---- D. 证据卡焦点面板标签遮挡复算 ----
    try:
        card_bgr = cv2.imread(str(card_png))
        boxes, pw, ph, fwin, scale, schem_scale = replicate_focus_labels(
            card, None, ga_map, tile_bbox)
        # 面板位置：按生成器版式算术复算（标题行模板匹配实测分数过低，不用）。
        # 核验：框内非白像素数（面板内容多，应 >10000）+ 上方 50px 标题行带深色
        # 文字（>1000 深色像素）。不用网格像素核验：焦点窗只有 1 纵 1 横两条
        # 网格线，且常被重叠区黄底盖住，网格数不能当定位依据（实测 CG008 仅 25px）。
        panel_origin = None
        grid_px = None
        nonwhite_px = None
        heading_dark_px = None
        best_off = (0, 0)
        if group is not None:
            try:
                fx0, fy0, pw2, ph2 = locate_focus_panel_layout(card, group, tile_bbox)
                card_gray = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2GRAY)
                nonwhite_px = int((card_gray[fy0:fy0 + ph2, fx0:fx0 + pw2] < 250).sum())
                heading_dark_px = int((card_gray[max(0, fy0 - 50):max(0, fy0 - 10),
                                                 CARD_MARGIN:1500] < 100).sum())
                grid = np.all(card_bgr == np.array([238, 238, 238], dtype=np.uint8), axis=2)
                grid_px = int(grid[fy0:fy0 + ph2, fx0:fx0 + pw2].sum())
                if (nonwhite_px > 10000 and heading_dark_px > 1000
                        and abs(pw2 - pw) <= 3 and abs(ph2 - ph) <= 3):
                    panel_origin = (fx0, fy0)
                    # 注：曾试过在 ±5px 内按面板外框深色像素精修原点，但面板内部
                    # 墨迹多，边上深色像素数不能当对齐依据（最优解冲到搜索边界，
                    # 反而把原点挪错），故撤掉；版式算术原点与卡图边框差约 1-3px，
                    # 边框核验用 3x3 邻域容差消化该偏差（见 measure_label_occlusion）。
            except Exception as e:  # noqa: BLE001
                res.setdefault("notes", []).append("面板位置版式复算失败：%s" % e)
        occ = measure_label_occlusion(card_bgr, panel_origin, boxes,
                                      focus_pts, fwin, scale, panel_size=(pw, ph))
        occ["panel_origin_px"] = list(panel_origin) if panel_origin else None
        occ["panel_grid_pixels_in_bbox"] = grid_px
        occ["panel_nonwhite_pixels_in_bbox"] = nonwhite_px
        occ["panel_heading_dark_pixels"] = heading_dark_px
        occ["panel_located_by"] = ("layout_arithmetic+content_check"
                                   if panel_origin else "not_located")
        occ["recomputed_panel_size_px"] = [pw, ph]
        occ["focus_zoom_vs_schematic"] = round(scale / schem_scale, 2)
        res["label_occlusion_focus_panel"] = occ
    except Exception as e:  # noqa: BLE001
        res["label_occlusion_focus_panel"] = {"error": "未跑成：%s" % e, "verified": False}

    # ---- E. 重复观测重合检验（组内共享同一全局弧的 CE 对） ----
    # 定义（按独立检查文档 §三.6）：取窗口内较短的那条弧，看它有多大比例落在
    # 另一弧 0.5 单位内（overlap_ratio），并在重叠段上量垂距与方向差。
    # 短弧窗口弧长 < 10 单位时检验无结论（重叠段太短，方向/垂距不可信）。
    dup_tests = []
    ces = card["continuation_edges"]
    for i in range(len(ces)):
        for j in range(i + 1, len(ces)):
            a, b = ces[i], ces[j]
            shared = set([a.get("global_arc_a"), a.get("global_arc_b")]) & \
                set([b.get("global_arc_a"), b.get("global_arc_b")])
            shared.discard(None)
            if not shared:
                continue
            other_a = a["global_arc_b"] if a["global_arc_a"] in shared else a["global_arc_a"]
            other_b = b["global_arc_b"] if b["global_arc_a"] in shared else b["global_arc_a"]
            if other_a not in ga_map or other_b not in ga_map:
                continue
            pl_x, pl_y = polyline(ga_map[other_a]), polyline(ga_map[other_b])
            cov_xy, _nx, len_x = coverage_fraction(pl_x, pl_y, 0.5, window=win)
            cov_yx, _ny, len_y = coverage_fraction(pl_y, pl_x, 0.5, window=win)
            if cov_xy is None or cov_yx is None:
                continue
            # 较短弧 = 窗口内弧长较短者
            if len_x <= len_y:
                short_pl, long_pl, short_id, long_id = pl_x, pl_y, other_a, other_b
                overlap_ratio, short_len = cov_xy, len_x
            else:
                short_pl, long_pl, short_id, long_id = pl_y, pl_x, other_b, other_a
                overlap_ratio, short_len = cov_yx, len_y
            pts_w, w_w, _lw = weighted_interval_samples(
                clip_polyline_to_window(short_pl, win))
            long_frags = clip_polyline_to_window(long_pl, win)
            ds = np.asarray([dist_to_fragments(p, long_frags)
                             for p in pts_w]) if len(pts_w) else np.array([])
            ds_in = ds[ds <= 0.5] if len(ds) else np.array([])
            w_in = w_w[ds <= 0.5] if len(ds) else np.array([])
            # 重叠段方向：短弧重叠段点集 vs 长弧（同窗口裁剪后）最近点集
            ta = tangent_of_points(pts_w[ds <= 0.5]) if len(ds_in) >= 2 else None
            tb = None
            if len(ds_in) >= 2:
                near_long = []
                for p in pts_w[ds <= 0.5]:
                    cands = [point_to_polyline_dist(p, f)
                             for f in long_frags if len(f) >= 2]
                    if cands:
                        near_long.append(min(cands, key=lambda c: c[0])[2])
                tb = tangent_of_points(np.asarray(near_long)) if len(near_long) >= 2 else None
            dir_diff = angle_diff_deg(ta, tb)
            conclusive = short_len >= 10.0
            dup_tests.append({
                "ce_pair": [a["continuation_id"], b["continuation_id"]],
                "shared_global_arc": sorted(shared),
                "compared_arcs": [other_a, other_b],
                "shorter_arc": short_id,
                "shorter_arc_window_length_units": round(short_len, 1),
                "longer_arc": long_id,
                "longer_arc_window_length_units": round(max(len_x, len_y), 1),
                "overlap_ratio_shorter_covered_tol0p5": round(overlap_ratio, 3),
                "cover_frac_x_on_y": round(cov_xy, 3),
                "cover_frac_y_on_x": round(cov_yx, 3),
                "mean_perp_dist_units_on_shorter": round(float(np.average(ds, weights=w_w)), 4) if len(ds) and w_w.sum() > 0 else None,
                "mean_perp_dist_units_on_overlap": round(float(np.average(ds_in, weights=w_in)), 4) if len(ds_in) and w_in.sum() > 0 else None,
                "p95_perp_dist_units_on_overlap": (round(weighted_percentile(ds_in, w_in, 95), 4) if len(ds_in) and w_in.sum() > 0 else None),
                "direction_diff_deg_on_overlap": (round(dir_diff, 1) if dir_diff is not None else None),
                "conclusive": bool(conclusive),
                "supports_duplicate_observation": bool(
                    conclusive and overlap_ratio >= T_DUP_OVERLAP and
                    len(ds_in) and w_in.sum() > 0 and
                    float(np.average(ds_in, weights=w_in)) <= T_DUP_PERP_UNITS and
                    dir_diff is not None and dir_diff <= T_DUP_DIR_DEG),
            })
    res["duplicate_tests"] = dup_tests

    # ---- F. 与 manual_truth 对照（只按脚本量出的数，阈值见文件头） ----
    upstream_ids = (list(group.get("continuation_ids") or [])
                    if group is not None else None)
    res["verdict_comparison"] = compare_verdict(card, res,
                                                upstream_ids=upstream_ids)
    res["overlay_png"] = "overlays/%s_overlay.png" % gid
    return res


def _focus_ink_ok(res):
    vals = []
    pw = res.get("pixel_window") or {}
    for f in pw.get("focus", []):
        if f.get("nearest_ink_units") is not None:
            vals.append(f["nearest_ink_units"])
    return bool(vals) and min(vals) <= T_FOCUS_INK_UNITS, (min(vals) if vals else None)


def _max_source_ink_clusters_at_radius(res, radius_px):
    best = 0
    pw = res.get("pixel_window") or {}
    for f in pw.get("focus", []):
        clusters = (f.get("source_ink_radial_clusters_by_radius_px") or {}).get(str(radius_px), [])
        best = max(best, len(clusters))
    return best


def _candidate_state(c):
    """逐候选 pass/fail/unknown（2026-12-15 GPT 第三轮复审 P1/P2）。

    距离按名义阈值 0.25 ± 量化不确定度 0.125 建 unknown 带，不硬切分：
    d<=0.125 可靠 pass；d>0.375 可靠 fail；其间 unknown（真值可能跨阈值）。
    切线差无量化带口径，>15° 直接 fail；量测缺失为 unknown。
    unknown 不是 fail，不能作为排除竞争候选的证据。
    """
    d = c.get("recomputed_dist_units")
    t = c.get("recomputed_arc_tangent_diff_deg")
    if d is None or t is None:
        return "unknown"
    if t > T_TANGENT_ALIGN_DEG or d > T_DIST_FAIL_MIN_UNITS:
        return "fail"
    if d <= T_DIST_PASS_MAX_UNITS:
        return "pass"
    return "unknown"


def _candidate_set(card, mt, winner, ces, upstream_ids=None):
    """候选集合完整性公共逻辑（合法连接与无法判断两分支共用，须在任一
    分支计算结论前执行）。

    declared = 卡面 continuation_edges ∪ manual_truth.per_ce ∪ {winner}。
    第四轮复审 P1（2026-12-15）：量测候选由 card.continuation_edges
    生成、declared 也含同一份清单，只比这两份发现不了同一候选同时从
    card 与 per_ce 漏掉。须再与上游权威候选全集 upstream_ids
    （stitch continuation_conflict_groups[].continuation_ids，主入口
    传入）独立核对：上游有而 declared 无（双边同时漏项）、declared 有
    而上游无、上游全集缺失/为空，集合均不完整。
    missing = (declared ∪ upstream) 中没量测到的；
    unexpected = 量测到却不在 declared ∪ upstream 的。
    任一差异非空或 declared/upstream 为空，唯一性/不可区分性均无从
    证实，禁止判一致或矛盾（fail-closed）。
    """
    declared = {ce["continuation_id"]
                for ce in card.get("continuation_edges", [])
                if ce.get("continuation_id")}
    declared |= set((mt.get("per_ce") or {}).keys())
    if winner:
        declared.add(winner)
    upstream = (set(upstream_ids) if upstream_ids is not None
                else set(card.get("upstream_continuation_ids") or []))
    upstream_missing = sorted(upstream - declared)
    declared_extra = sorted(declared - upstream)
    missing = sorted((declared | upstream) - set(ces))
    unexpected = sorted(set(ces) - declared - upstream)
    states = {cid: _candidate_state(c) for cid, c in ces.items()}
    for cid in missing:
        states[cid] = "missing"
    return {"declared": declared, "upstream": upstream,
            "upstream_missing_from_declared": upstream_missing,
            "declared_not_in_upstream": declared_extra,
            "missing": missing, "unexpected": unexpected,
            "states": states,
            "complete": bool(declared) and bool(upstream)
            and not missing and not unexpected
            and not upstream_missing and not declared_extra}


def compare_verdict(card, res, upstream_ids=None):
    mt = card.get("manual_truth") or {}
    verdict = mt.get("verdict")
    winner = mt.get("winner_ce")
    ces = {c["continuation_id"]: c for c in res.get("continuation_edges_measured", [])}
    out = {"manual_verdict": verdict, "winner_ce": winner, "conclusion": None,
           "reasons": [], "flags": {}}
    ink_ok, ink_min = _focus_ink_ok(res)
    incident24 = _max_source_ink_clusters_at_radius(res, 24)
    out["flags"] = {"focus_nearest_ink_units_min": ink_min,
                    "focus_ink_within_2_units": ink_ok,
                    "source_ink_radial_clusters_at_r24px": incident24}
    # 候选边间距/切线两两差只作参考量：覆盖率随弧长变化不能选边
    # （CG008 重叠长度同为 176.4px，覆盖率 0.441 vs 0.248 只是弧长差），
    # 接续共线性在焦点外拐弯时不可信，同样只作参考量。
    # P1（2026-12-15）：最大两两差超阈值不能证明唯一可选（0.60/1.00/1.05
    # 全部不合法时最大差 0.45 却无一可选）；“代码可区分”须候选集合完整、
    # 恰有一候选可靠 pass 且其余全部可靠 fail。
    meas = list(ces.values())
    diffs = {"dist": 0.0, "tangent": 0.0}
    for i in range(len(meas)):
        for j in range(i + 1, len(meas)):
            a, b = meas[i], meas[j]
            if a.get("recomputed_dist_units") is not None and b.get("recomputed_dist_units") is not None:
                diffs["dist"] = max(diffs["dist"], abs(a["recomputed_dist_units"] - b["recomputed_dist_units"]))
            if a.get("recomputed_arc_tangent_diff_deg") is not None and b.get("recomputed_arc_tangent_diff_deg") is not None:
                diffs["tangent"] = max(diffs["tangent"], abs(a["recomputed_arc_tangent_diff_deg"] - b["recomputed_arc_tangent_diff_deg"]))
    out["flags"]["candidate_separation"] = {k: round(v, 4) for k, v in diffs.items()}
    cand = _candidate_set(card, mt, winner, ces, upstream_ids)
    declared, missing = cand["declared"], cand["missing"]
    unexpected, states = cand["unexpected"], cand["states"]
    pass_ids = sorted(cid for cid, st in states.items() if st == "pass")
    unique_pass = (cand["complete"] and len(pass_ids) == 1
                   and all(st == "fail" for cid, st in states.items()
                           if cid != pass_ids[0]))
    # 第四轮复审 P1：可区分还须焦点有可靠源图墨迹（ink_ok）。焦点无墨迹
    # 或超有线阈值时，即使唯一 pass/其余 fail，也不能判代码可区分/矛盾
    # ——几何候选再唯一，没有源图墨迹证据支撑焦点处真有线经过。
    distinguishable = bool(unique_pass and ink_ok)
    out["flags"]["candidates_distinguishable_by_code"] = bool(distinguishable)
    if verdict in ("无法判断", "合法连接"):
        out["flags"]["candidate_states"] = states
        out["flags"]["candidate_set_declared"] = sorted(declared)
        out["flags"]["candidate_set_missing"] = missing
        out["flags"]["candidate_set_unexpected"] = unexpected
        out["flags"]["candidate_set_complete"] = cand["complete"]
        out["flags"]["candidate_set_upstream"] = sorted(cand["upstream"])
        out["flags"]["candidate_set_upstream_missing_from_declared"] = \
            cand["upstream_missing_from_declared"]
        out["flags"]["candidate_set_declared_not_in_upstream"] = \
            cand["declared_not_in_upstream"]
    # 所缺的非几何证据：对侧 BX 实体缺失（bx_b 为空）是图像几何补不上的。
    missing_nongeometric = []
    for ce in card.get("continuation_edges", []):
        if not ce.get("bx_b"):
            missing_nongeometric.append("%s 对侧无 BX 实体（只有虚拟投影点）" % ce["continuation_id"])
    out["flags"]["missing_nongeometric_evidence"] = sorted(set(missing_nongeometric))

    if verdict in (None, "未标注"):
        out["conclusion"] = "未对照（无人工真值）"
        out["reasons"].append("manual_truth.verdict 为未标注，无对照基准。")
        return out
    if verdict == "无法判断":
        if not cand["complete"]:
            # P1：集合不完整时差值再小也不能判“代码亦无法区分”
            # （声明 CE1/CE2 只测到 CE1 时差值为 0 是缺测，不是不可区分）。
            out["conclusion"] = "无法判断（候选集合不完整）"
            out["reasons"].append(
                "候选集合不完整（声明 %s，上游全集 %s，上游有而声明无 %s，"
                "声明有而上游无 %s，量测缺失 %s，未声明量测 %s），"
                "代码是否可区分无从证实，维持无法判断。"
                % (sorted(declared), sorted(cand["upstream"]),
                   cand["upstream_missing_from_declared"],
                   cand["declared_not_in_upstream"], missing, unexpected))
        elif unique_pass and not ink_ok:
            out["conclusion"] = "无法判断（焦点墨迹证据不足）"
            out["reasons"].append(
                "候选集合完整且唯一候选 %s 可靠 pass、其余全部可靠 fail，"
                "但焦点最近源墨迹 %s 超过有线上限 %.1f 单位（或无墨迹量测），"
                "源图墨迹证据不足，不能判代码可区分，维持无法判断。"
                % (pass_ids[0],
                   ("%.3f 单位" % ink_min) if ink_min is not None else "缺失",
                   T_FOCUS_INK_UNITS))
        elif distinguishable:
            out["conclusion"] = "矛盾：代码可区分候选边，人工判无法判断"
            out["reasons"].append(
                "候选集合完整（含上游全集核对）、焦点墨迹在有线阈值内，恰有唯一候选 %s 可靠 pass、其余全部可靠 "
                "fail（逐候选状态 %s），代码可唯一选边；两两差参考量 %s。"
                % (pass_ids[0], states, diffs))
        else:
            out["conclusion"] = "一致（代码亦无法区分）"
            out["reasons"].append(
                "候选集合完整，但无唯一可靠 pass 候选（逐候选状态 %s："
                "pass 须 d<=%.3f、fail 须 d>%.3f 或切线差>%.0f°，其间为 "
                "unknown），代码同样无法选边；两两差与接续共线性为参考量，"
                "不参与判定。"
                % (states, T_DIST_PASS_MAX_UNITS, T_DIST_FAIL_MIN_UNITS,
                   T_TANGENT_ALIGN_DEG))
            if missing_nongeometric:
                out["reasons"].append("所缺证据是非几何的：%s；图像几何补不上，维持无法判断。" % "；".join(sorted(set(missing_nongeometric))))
        return out
    if verdict == "合法连接":
        # R3 + P1/P2：只有胜者可靠 pass、其余候选全部可靠 fail 且集合
        # 完整，才判一致；unknown（含临界量化带）不是 fail。
        w = ces.get(winner) if winner else None
        if w is None:
            out["conclusion"] = "无法判断（胜者候选缺失）"
            out["reasons"].append(
                "胜者 %s 不在复算表中（声明候选 %s，缺失 %s），"
                "唯一性无从证实。" % (winner, sorted(declared), missing))
            return out
        if states.get(winner) == "unknown":
            if (w.get("recomputed_dist_units") is None
                    or w.get("recomputed_arc_tangent_diff_deg") is None):
                out["conclusion"] = "无法判断（胜者量测缺失）"
                out["reasons"].append(
                    "胜者 %s 附着间距/弧切线差量测缺失（unknown），"
                    "不能判一致。" % winner)
            else:
                out["conclusion"] = "无法判断（胜者处于临界 unknown 带）"
                out["reasons"].append(
                    "胜者 %s 附着间距 %.4f 单位落在名义阈值 %.2f±量化"
                    "不确定度 %.3f 的 unknown 带（%.3f, %.3f] 内，真值可能"
                    "跨过阈值，不能可靠判 pass。"
                    % (winner, w["recomputed_dist_units"],
                       T_DIST_SMALL_UNITS, T_DIST_QUANT_UNCERTAINTY_UNITS,
                       T_DIST_PASS_MAX_UNITS, T_DIST_FAIL_MIN_UNITS))
            return out
        problems = []
        if w["recomputed_dist_units"] > T_DIST_FAIL_MIN_UNITS:
            problems.append(
                "胜者附着间距 %.4f 单位，超过可靠 fail 下限 %.3f"
                "（名义阈值 %.2f+量化不确定度 %.3f）"
                % (w["recomputed_dist_units"], T_DIST_FAIL_MIN_UNITS,
                   T_DIST_SMALL_UNITS, T_DIST_QUANT_UNCERTAINTY_UNITS))
        if w["recomputed_arc_tangent_diff_deg"] > T_TANGENT_ALIGN_DEG:
            problems.append("胜者弧切线差 %s°，超过同向上限 %.0f°"
                            % (w["recomputed_arc_tangent_diff_deg"],
                               T_TANGENT_ALIGN_DEG))
        # 第五轮复审 P1-2：墨迹量测缺失（ink_min=None）不等于测得无
        # 墨迹，不得进 problems 判矛盾（旧逻辑显示 -1.000 单位）；
        # 只有实测超阈值才算矛盾证据，缺失改判无法判断（见下）。
        if ink_min is not None and ink_min > T_FOCUS_INK_UNITS:
            problems.append("焦点处最近源墨迹 %.3f 单位，超过有线上限 %.1f 单位"
                            % (ink_min, T_FOCUS_INK_UNITS))
        if problems:
            out["conclusion"] = "矛盾"
            out["reasons"] = problems
            return out
        if ink_min is None:
            out["conclusion"] = "无法判断（焦点墨迹量测缺失）"
            out["reasons"].append(
                "胜者几何通过，但焦点墨迹无有效量测（nearest_ink_units "
                "缺失/空 focus），缺失量测不等于测得无墨迹，"
                "不能判一致也不能判矛盾，维持无法判断。")
            return out
        others_pass = sorted(cid for cid, st in states.items()
                              if cid != winner and st == "pass")
        others_unexcluded = sorted(
            cid for cid, st in states.items()
            if cid != winner and st in ("unknown", "missing"))
        if others_pass:
            out["conclusion"] = "无法判断（多候选均满足胜者条件，无法区分）"
            out["reasons"].append(
                "胜者 %s 通过，但候选 %s 同样可靠 pass，"
                "唯一性不成立，代码无法区分。" % (winner, others_pass))
        elif unexpected:
            out["conclusion"] = "无法判断（存在未声明候选）"
            out["reasons"].append(
                "复算表含未声明候选 %s，候选集合不完整"
                "（candidate_set_complete=False），胜者唯一性未证实。"
                % unexpected)
        elif others_unexcluded:
            out["conclusion"] = "无法判断（存在未能排除的候选）"
            out["reasons"].append(
                "胜者 %s 通过，但候选 %s 为 unknown/missing：unknown 不是 "
                "fail，不能作为排除竞争候选的证据，胜者唯一性未证实。"
                % (winner, others_unexcluded))
        elif not cand["complete"]:
            # 第五轮复审 P1-1：合法连接结论前统一 fail-closed 检查候选
            # 集合完整性。声明集合比上游权威全集多出 CE 且该 CE 可靠
            # fail 时，complete=False 旧逻辑仍可判一致（第四轮测试只
            # 覆盖无法判断分支）；集合不完整禁止判一致。
            out["conclusion"] = "无法判断（候选集合不完整）"
            out["reasons"].append(
                "胜者 %s 通过、其余量测候选全部可靠 fail，但候选集合"
                "不完整（声明 %s，上游全集 %s，上游有而声明无 %s，"
                "声明有而上游无 %s，量测缺失 %s，未声明量测 %s，"
                "candidate_set_complete=False），胜者唯一性未证实，"
                "禁止判一致。"
                % (winner, sorted(declared), sorted(cand["upstream"]),
                   cand["upstream_missing_from_declared"],
                   cand["declared_not_in_upstream"], missing, unexpected))
        else:
            out["conclusion"] = "一致"
            out["reasons"].append(
                "胜者可靠 pass（附着间距<=%.3f、弧切线差<=%.0f°）、焦点墨迹"
                "在阈值内，其余候选全部可靠 fail 且候选集合完整，胜者唯一"
                "通过（逐候选状态见 flags.candidate_states）。"
                % (T_DIST_PASS_MAX_UNITS, T_TANGENT_ALIGN_DEG))
        return out
    if verdict == "重复观测":
        # R2：按 manual_truth.duplicate_ces 建预期关系图，逐边输出
        # 通过/失败/无结论；全部预期边通过才判组级一致（环路一致性），
        # 任一失败/无结论边降为无法判断，禁止传递连通洗白。
        tests = res.get("duplicate_tests") or []
        nodes = list(mt.get("duplicate_ces") or [])
        by_pair = {tuple(sorted(t["ce_pair"])): t for t in tests}
        edges = []
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                pair = tuple(sorted((nodes[i], nodes[j])))
                t = by_pair.get(pair)
                if t is None:
                    state = "无结论（无共享全局弧，未做重合检验）"
                elif t["supports_duplicate_observation"]:
                    state = "通过"
                elif t.get("conclusive"):
                    state = "失败"
                else:
                    state = "无结论（短弧窗口弧长不足 10 单位）"
                edges.append({"ce_pair": list(pair), "state": state,
                              "overlap_ratio": (t or {}).get(
                                  "overlap_ratio_shorter_covered_tol0p5")})
        out["flags"]["duplicate_expected_edges"] = edges
        if len(nodes) < 2:
            out["conclusion"] = "无法判断（duplicate_ces 少于 2 条，无预期关系可验）"
            out["reasons"].append("manual_truth.duplicate_ces=%s。" % nodes)
            return out
        # R2 收紧（2026-12-14 Gimi 双查不通过后）：环路一致性校验。
        # 任一预期边失败，组级不得判一致，禁止靠第三方节点传递连通
        # 洗白失败边；无结论边同理保守处理，不得靠传递洗白。
        # 全部预期边通过才判组级一致。
        failed = [e for e in edges if e["state"] == "失败"]
        inconclusive = [e for e in edges if e["state"].startswith("无结论")]
        if failed:
            names = "、".join("%s–%s" % tuple(e["ce_pair"]) for e in failed)
            out["conclusion"] = "无法判断（预期边失败：%s）" % names
            out["reasons"].append(
                "duplicate_ces %s 的预期关系逐边见 flags.duplicate_expected_edges；"
                "失败边 %s 未通过重合检验，环路一致性不成立，"
                "不许经其余通过边传递连通洗白，组级降为无法判断。"
                % (nodes, [e["ce_pair"] for e in failed]))
        elif inconclusive:
            names = "、".join("%s–%s" % tuple(e["ce_pair"])
                              for e in inconclusive)
            out["conclusion"] = "无法判断（预期边无结论：%s）" % names
            out["reasons"].append(
                "duplicate_ces %s 的预期关系逐边见 flags.duplicate_expected_edges；"
                "无结论边 %s 证据不足，保守处理：不许靠传递连通洗白，"
                "组级降为无法判断。"
                % (nodes, [e["ce_pair"] for e in inconclusive]))
        else:
            out["conclusion"] = "一致"
            out["reasons"].append(
                "duplicate_ces %s 的预期关系逐边见 flags.duplicate_expected_edges；"
                "全部预期边通过重合检验，环路一致性成立，组级一致。" % nodes)
        return out
    if verdict == "同一多分支节点":
        # R5（2026-12-14 第二轮复审）：源图墨迹径向簇含文字、连接器轮廓、
        # 标注与表格线，只作观察量，绝不参与一致/矛盾判定。缺少独立的
        # 导线中心线/拓扑证据时一律无法判断，簇数多少都不改变结论。
        out["conclusion"] = "无法判断（缺少独立导线拓扑证据）"
        out["reasons"].append(
            "源图墨迹径向簇（r=24px 处 %d 个）只作样本观察，不代表导线"
            "入射方向，不参与判定；本脚本无独立导线中心线/拓扑证据"
            "证实或证伪多分支节点，判无法判断。" % incident24)
        return out
    if verdict == "错误连接":
        bad = []
        for c in meas:
            if (c.get("recomputed_dist_units") or 0) > T_DIST_SMALL_UNITS or \
               (c.get("recomputed_arc_tangent_diff_deg") or 0) > 30.0:
                bad.append(c["continuation_id"])
        if winner is None and bad:
            out["conclusion"] = "一致"
            out["reasons"].append("无胜者，且候选边 %s 几何指标超限（间距>%.2f 或切线差>30°）。" % (bad, T_DIST_SMALL_UNITS))
        elif winner is None:
            out["conclusion"] = "无法判断（候选边几何指标未超限，代码无法证伪）"
            out["reasons"].append("无胜者，但候选边复算指标均在限内，图像几何不足以判定错误连接。")
        else:
            out["conclusion"] = "矛盾：人工判错误连接却有胜者 CE"
        return out
    out["conclusion"] = "未对照（未知 verdict：%s）" % verdict
    return out


def format_group_log_lines(res):
    """逐组详细诊断日志行（R7）：候选量测/状态、重复观测逐边、结论与
    原因、notes、fail_class/fail_reason、overlay 生成情况。纯函数可测。"""
    lines = []
    vc = res.get("verdict_comparison") or {}
    flags = vc.get("flags") or {}
    states = flags.get("candidate_states") or {}
    ces = res.get("continuation_edges_measured") or []
    lines.append("  候选量测 %d 条：" % len(ces))
    for c in ces:
        cid = c.get("continuation_id")
        lines.append(
            "    %s dist=%s tangent=%s collinearity=%s state=%s" % (
                cid, c.get("recomputed_dist_units"),
                c.get("recomputed_arc_tangent_diff_deg"),
                c.get("continuation_collinearity_deg"),
                states.get(cid, "-")))
    if flags.get("candidate_set_missing"):
        lines.append("  候选集合缺失：%s" % flags["candidate_set_missing"])
    for e in flags.get("duplicate_expected_edges") or []:
        lines.append("  重复观测预期边 %s：%s（overlap=%s）"
                     % ("–".join(e["ce_pair"]), e["state"],
                        e.get("overlap_ratio")))
    for t in res.get("duplicate_tests") or []:
        lines.append(
            "  重复检验 %s overlap=%s shorter_len=%s mean_perp=%s "
            "dir_diff=%s conclusive=%s supports=%s" % (
                "–".join(t.get("ce_pair") or []),
                t.get("overlap_ratio_shorter_covered_tol0p5"),
                t.get("shorter_arc_window_length_units"),
                t.get("mean_perp_dist_units_on_overlap"),
                t.get("direction_diff_deg_on_overlap"),
                t.get("conclusive"),
                t.get("supports_duplicate_observation")))
    lines.append("  status=%s conclusion=%s"
                 % (res.get("status"), vc.get("conclusion")))
    for r in vc.get("reasons") or []:
        lines.append("  原因：%s" % r)
    lines.append("  fail_class=%s fail_reason=%s"
                 % (res.get("fail_class"), res.get("fail_reason")))
    for n in res.get("notes") or []:
        lines.append("  notes：%s" % n)
    lines.append("  overlay=%s" % (res.get("overlay_path")
                                   or "未生成（见 notes）"))
    return lines


# ---------------- 叠加图 ----------------

def make_overlay(gid, res, ga_map, tile_bbox, out_dir, group=None):
    """左：源窗口拼接图 + 全局弧折线 + 焦点 + 径向采样圈；
    右：证据卡焦点面板裁切 + 焦点圆盘。只作定位核验用，不作测量依据。"""
    card_json_path = CARDS_DIR / ("%s_evidence.json" % gid)
    card = json.loads(card_json_path.read_text(encoding="utf-8"))
    win = tuple(float(v) for v in card["window_drawing"])
    tiles = [t["tile"] for t in card["tiles"]]
    canvas, _ = stitch_window_canvas(tiles, tile_bbox, win)
    rgb = cv2.cvtColor(canvas, cv2.COLOR_GRAY2RGB)
    x1, y1, x2, y2 = win

    def xf(p):
        return ((p[0] - x1) * PPU, (y2 - p[1]) * PPU)

    gas = []
    att = card.get("attachment", {}) or {}
    if att.get("global_arc_id"):
        gas.append(att["global_arc_id"])
    for ce in card["continuation_edges"]:
        for k in ("global_arc_a", "global_arc_b"):
            if ce.get(k) and ce[k] not in gas:
                gas.append(ce[k])
    img = Image.fromarray(rgb)
    dr = ImageDraw.Draw(img)
    for i, g in enumerate(gas):
        pts = [xf(p) for p in decimate(ga_map.get(g, [])) if x1 <= p[0] <= x2 and y1 <= p[1] <= y2]
        if len(pts) >= 2:
            dr.line(pts, fill=hex_rgb(GA_COLORS[i % len(GA_COLORS)]), width=3)
    for p in [tuple(map(float, q)) for q in card["focus_points_drawing"]]:
        cx, cy = xf(p)
        dr.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], outline=(255, 0, 0), width=3)
        for r in RADIAL_RADII_PX:
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(150, 150, 150), width=1)
    left = img.copy()
    # 右：焦点面板（版式算术定位；失败则用白底占位）
    card_bgr = cv2.imread(str(CARDS_DIR / ("%s_evidence.png" % gid)))
    right = Image.new("RGB", (400, 300), "white")
    try:
        if group is not None:
            fx0, fy0, pw, ph = locate_focus_panel_layout(card, group, tile_bbox)
            right = Image.fromarray(cv2.cvtColor(
                card_bgr[fy0:fy0 + ph, fx0:fx0 + pw], cv2.COLOR_BGR2RGB))
    except Exception:  # noqa: BLE001
        pass
    # 等比拼合（左宽 900）
    lw = 900
    lh = int(left.height * lw / max(1, left.width))
    left = left.resize((lw, lh))
    rw = 900
    rh = int(right.height * rw / max(1, right.width))
    right = right.resize((rw, rh))
    h = max(lh, rh)
    combo = Image.new("RGB", (lw + 20 + rw, h), "white")
    combo.paste(left, (0, 0))
    combo.paste(right, (lw + 20, 0))
    out = out_dir / "overlays" / ("%s_overlay.png" % gid)
    out.parent.mkdir(parents=True, exist_ok=True)
    combo.save(out)
    return str(out)


# ---------------- 主入口 ----------------

def main(argv=None):
    global ROOT, CARDS_DIR, TRUTH_DIR, STITCH_PATH
    ap = argparse.ArgumentParser(description="22 张冲突证据卡独立代码测量（只读）")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--out", default=None,
                    help="输出目录（默认 <root>/qa/gpt_image_analysis_20261213）")
    ap.add_argument("--groups", nargs="*", default=None,
                    help="只跑指定组，如 CG008 CG021（默认全部 CG001-CG022）")
    ap.add_argument("--input-manifest", default=None,
                    help="冻结输入 manifest（默认 <root>/%s）" % INPUT_MANIFEST_REL)
    ap.add_argument("--freeze-input-manifest", action="store_true",
                    help="按当前输入文件生成冻结 manifest 后退出（显式动作）")
    args = ap.parse_args(argv)
    ROOT = Path(args.root)
    CARDS_DIR = ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261212"
    TRUTH_DIR = ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
    STITCH_PATH = ROOT / "qa/stitch_pilot/stitch_result_65tiles.json"
    out_dir = Path(args.out) if args.out else ROOT / "qa/gpt_image_analysis_20261213"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "overlays").mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    run = {"command": " ".join(sys.argv),
           "python": sys.version.split()[0],
           "opencv": cv2.__version__,
           "numpy": np.__version__,
           "pillow": Image.__version__ if hasattr(Image, "__version__") else "unknown",
           "started_at_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
           "root": str(ROOT), "out_dir": str(out_dir)}
    log_lines = []

    def log(msg=""):
        log_lines.append(str(msg))
        print(msg, flush=True)

    log("== GPT 第十九轮图片代码分析（独立测量） ==")
    log("root=%s out=%s" % (ROOT, out_dir))
    log("command: %s" % run["command"])
    log("python: %s opencv: %s numpy: %s pillow: %s"
        % (run["python"], run["opencv"], run["numpy"], run["pillow"]))
    log("started: %s" % run["started_at_local"])

    manifest_path = Path(args.input_manifest) if args.input_manifest \
        else ROOT / INPUT_MANIFEST_REL
    all_groups_pre = sorted(p.stem.replace("_evidence", "")
                            for p in CARDS_DIR.glob("CG*_evidence.json"))
    if args.freeze_input_manifest:
        files = {}
        rels = ["qa/stitch_pilot/stitch_result_65tiles.json"]
        for gid in all_groups_pre:
            rels.extend(group_input_relpaths(gid))
        tiles_used = set()
        for gid in all_groups_pre:
            card = json.loads((CARDS_DIR / ("%s_evidence.json" % gid))
                              .read_text(encoding="utf-8"))
            for t in card.get("tiles", []):
                tiles_used.add(t["tile"])
        for tile in sorted(tiles_used):
            rels.append("qa/tiles/%s/%s_full_8px.png" % (tile, tile))
        for rel in rels:
            path = ROOT / rel
            files[rel] = {"bytes": path.stat().st_size,
                          "sha256": sha256_file(path)}
        manifest = {
            "frozen_at_local": time.strftime("%Y-%m-%d %H:%M:%S"),
            "note": "R6 冻结输入 manifest：运行前逐项比对字节与 SHA-256，"
                    "不符停组（卡文件）或停全局（stitch/源渲染图）并分类报错。"
                    "冻结锚点为冻结时本地输入；与 MANIFEST_20261214 输入表"
                    "核对一致，唯 CG021 v1 真值 JSON 于 2026-12-13 "
                    "hydrogen 确认后追加（verdict 未变），以本冻结值为准。",
            "files": files}
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False,
                                            indent=2), encoding="utf-8")
        log("冻结 manifest 已写：%s（%d 个文件）" % (manifest_path, len(files)))
        (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                            encoding="utf-8")
        return 0
    if not manifest_path.exists():
        log("致命错误：缺冻结输入 manifest：%s（先 --freeze-input-manifest）"
            % manifest_path)
        (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                            encoding="utf-8")
        return 1
    manifest_obj, manifest_problems = parse_input_manifest_text(
        manifest_path.read_text(encoding="utf-8"))
    if manifest_obj is not None:
        tiles_used = set()
        for gid in all_groups_pre:
            try:
                card_pre = json.loads(
                    (CARDS_DIR / ("%s_evidence.json" % gid))
                    .read_text(encoding="utf-8"))
            except Exception as e:  # noqa: BLE001
                manifest_problems.append(
                    {"path": "qa/stitch_pilot/"
                             "conflict_evidence_cards_20261212/"
                             "%s_evidence.json" % gid,
                     "class": "证据卡预读失败", "detail": str(e)})
                continue
            for t in card_pre.get("tiles", []):
                tiles_used.add("qa/tiles/%s/%s_full_8px.png"
                               % (t["tile"], t["tile"]))
        manifest_problems += validate_input_manifest(
            manifest_obj["files"], all_groups_pre, sorted(tiles_used))
    if manifest_problems:
        log("致命错误：冻结 manifest 结构/完整性校验未过：%s"
            % manifest_problems)
        (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                            encoding="utf-8")
        return 1
    expected_inputs = manifest_obj["files"]
    run["input_manifest"] = str(manifest_path)
    run["input_manifest_sha256"] = sha256_file(manifest_path)
    global_rels = [r for r in expected_inputs
                   if r.startswith("qa/stitch_pilot/stitch_result")
                   or r.startswith("qa/tiles/")]
    global_problems = verify_frozen_inputs(expected_inputs, ROOT, global_rels)
    log("输入哈希门禁（全局 stitch+源渲染图 %d 项）：%s"
        % (len(global_rels), "通过" if not global_problems else global_problems))
    if global_problems:
        log("致命错误：全局输入哈希门禁未过，停全局。")
        (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                            encoding="utf-8")
        return 1

    if not STITCH_PATH.exists():
        log("致命错误：缺 stitch_result：%s" % STITCH_PATH)
        (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                            encoding="utf-8")
        return 1
    stitch = json.loads(STITCH_PATH.read_text(encoding="utf-8"))
    ga_map = {a["global_arc_id"]: a.get("points_drawing", [])
              for a in stitch["global_arcs"]}
    tile_bbox = {t["tile"]: t["bbox_drawing"] for t in stitch["tiles"]}
    group_map = {g["conflict_group_id"]: g
                 for g in stitch.get("continuation_conflict_groups", [])}
    run["stitch_result_sha256"] = sha256_file(STITCH_PATH)
    run["n_global_arcs"] = len(ga_map)

    all_groups = sorted(p.stem.replace("_evidence", "")
                        for p in CARDS_DIR.glob("CG*_evidence.json"))
    groups = args.groups or all_groups
    log("groups: %s" % " ".join(groups))

    results = []
    for gid in groups:
        log("--- %s ---" % gid)
        try:
            res = analyze_group(gid, ga_map, None, tile_bbox, out_dir,
                                group=group_map.get(gid),
                                expected_inputs=expected_inputs)
        except Exception as e:  # noqa: BLE001
            log(traceback.format_exc())
            res = {"group": gid, "status": "未跑成", "fail_class": "算法未检出",
                   "fail_reason": "analyze_group 异常：%s" % e}
        gate = res.get("input_hash_gate") or {}
        log("  输入哈希门禁：%s" % ("通过" if gate.get("passed")
                                    else gate.get("problems")))
        if res.get("status") == "完成":
            try:
                res["overlay_path"] = make_overlay(gid, res, ga_map, tile_bbox, out_dir,
                                                   group=group_map.get(gid))
            except Exception as e:  # noqa: BLE001
                log(traceback.format_exc())
                res["overlay_path"] = None
                res.setdefault("notes", []).append("叠加图未生成：%s" % e)
        results.append(res)
        for line in format_group_log_lines(res):
            log(line)

    # 汇总
    verdict_dist = {}
    compare_dist = {}
    n_done = 0
    for r in results:
        mt = (r.get("integrity") or {}).get("manual_truth") or {}
        v = mt.get("verdict")
        verdict_dist[v] = verdict_dist.get(v, 0) + 1
        c = (r.get("verdict_comparison") or {}).get("conclusion")
        compare_dist[c] = compare_dist.get(c, 0) + 1
        if r.get("status") == "完成":
            n_done += 1
    dt = time.time() - t0
    run.update({"finished_at_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                "elapsed_seconds": round(dt, 1),
                "n_groups": len(results), "n_completed": n_done,
                "verdict_distribution_manual_truth": verdict_dist,
                "verdict_comparison_distribution": compare_dist})
    exit_code = 0 if n_done == len(results) else 2
    run["exit_code"] = exit_code

    payload = {"run": run, "groups": results}
    (out_dir / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 逐组数值表（供报告直接引用，不手抄）
    lines = ["# 逐组数值表（由 code/gpt_image_analysis_20261213.py 输出）",
             "",
             "运行：`%s`；退出码 %d；耗时 %.1f s；Python %s；OpenCV %s；numpy %s。" % (
                 run["command"], exit_code, dt, run["python"], run["opencv"], run["numpy"]),
             "人工真值 verdict 分布：%s；代码对照结论分布：%s。" % (verdict_dist, compare_dist),
             "",
             "| 组 | 人工 verdict | 代码对照结论 | 胜者 CE | 附着间距复算（单位） | 弧切线差复算（°） | "
             "接续共线性（°） | 焦点最近墨迹（单位） | r24 源图墨迹径向簇数（观察量） | 焦点标签遮挡（圆盘占比） | 叠加图 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        mt = (r.get("integrity") or {}).get("manual_truth") or {}
        vc = (r.get("verdict_comparison") or {}).get("conclusion") or "-"
        dists = "; ".join("%s=%.4f" % (c["continuation_id"], c["recomputed_dist_units"])
                          for c in r.get("continuation_edges_measured", [])
                          if c.get("recomputed_dist_units") is not None) or "-"
        tangs = "; ".join("%s=%.1f" % (c["continuation_id"], c["recomputed_arc_tangent_diff_deg"])
                          for c in r.get("continuation_edges_measured", [])
                          if c.get("recomputed_arc_tangent_diff_deg") is not None) or "-"
        collin = "; ".join("%s=%.1f" % (c["continuation_id"], c["continuation_collinearity_deg"])
                           for c in r.get("continuation_edges_measured", [])
                           if c.get("continuation_collinearity_deg") is not None) or "-"
        ink = "-"
        pw = r.get("pixel_window") or {}
        vals = [f["nearest_ink_units"] for f in pw.get("focus", [])
                if f.get("nearest_ink_units") is not None]
        if vals:
            ink = "%.3f" % min(vals)
        incident = "-"
        if pw.get("focus"):
            incident = str(max(len(f.get("source_ink_radial_clusters_by_radius_px", {}).get("24", []))
                               for f in pw["focus"]))
        occ = "-"
        lo = r.get("label_occlusion_focus_panel") or {}
        if lo.get("per_focus"):
            occ = "; ".join("%.3f" % f["disc_occlusion_fraction"] for f in lo["per_focus"])
            if not lo.get("replication_verified"):
                occ += "（未核验）"
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["group"], mt.get("verdict"), vc, mt.get("winner_ce"),
            dists, tangs, collin, ink, incident, occ,
            ("`%s`" % r.get("overlay_path")) if r.get("overlay_path") else "-"))
    lines.append("")
    (out_dir / "report_table.md").write_text("\n".join(lines), encoding="utf-8")
    log("finished: %s" % run["finished_at_local"])
    log("elapsed_seconds: %.1f" % dt)
    log("groups: %d completed: %d" % (len(results), n_done))
    log("verdict_distribution_manual_truth: %s" % verdict_dist)
    log("verdict_comparison_distribution: %s" % compare_dist)
    for r in results:
        log("终态 %s status=%s conclusion=%s fail_class=%s" % (
            r["group"], r.get("status"),
            (r.get("verdict_comparison") or {}).get("conclusion"),
            r.get("fail_class")))
    log("exit_code: %d" % exit_code)
    log("== 完成：%d/%d 组，退出码 %d，耗时 %.1fs ==" % (n_done, len(results), exit_code, dt))
    log("results: %s" % (out_dir / "results.json"))
    log("table: %s" % (out_dir / "report_table.md"))
    (out_dir / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                        encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
