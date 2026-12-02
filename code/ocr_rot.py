# -*- coding: utf-8 -*-
"""旋转数字OCR（第六轮阶段4，GPT第五轮复审P1-3）。

病根：段长数字沿段方向旋转（竖排/斜排），整图0° OCR只认出碎片
（2026-12-02实测：tileA"82"认成'8''2'、"95"认成'6''5'、"205"认成'忆'）。
做法（纯像素，不读DXF文字实体）：
- 旋转角取自阶段3段方向（段两端连线方向，图像坐标atan2(dy,dx)，
  归一(-90,90]），分箱后整图旋转再OCR；±90必跑（竖排数字）。
  符号约定（探针实测）：cv2旋转角=+段向角时段向文字变水平可读。
- 旋转后OCR框经逆仿射映射回原图坐标；字向由映射后四点框长边算
  （原box_angle_deg取上边，竖排字上边是短边，角度恒≈0，属旧病灶；
  本模块对基线与旋转条目统一按长边重算angle_deg并在报告注明）。
- 合并去重：中心距<=OCR_DEDUPE_CENTER_PX视为同一处文字；
  同文本留高置信（并列优先0°基线）；异文本同组保留置信最高一条，
  被舍条目记入去重统计（不静默丢弃，报告可查）。
"""
import math

import cv2
import numpy as np

import config
import ocr_tile


def _norm180(ang):
    while ang > 90:
        ang -= 180
    while ang <= -90:
        ang += 180
    return ang


def segment_rotation_angles(segments_list):
    """由段表（path_px）导出旋转角集合（不含0）。

    segments_list：多份拓扑段表合并传入。段向=两端连线方向；
    距0/±90在OCR_ROT_AXIS_EXCLUDE_DEG内的不另加（基线与±90覆盖）；
    其余按OCR_ROT_BIN_DEG分箱取箱中心。±90恒在集合内。
    返回 (angles_sorted, dir_hist) dir_hist为原始段向计数供报告。
    """
    dirs = []
    for s in segments_list:
        pts = s.get("path_px") or []
        if len(pts) < 2:
            continue
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        if x1 == x2 and y1 == y2:
            continue
        dirs.append(_norm180(math.degrees(math.atan2(y2 - y1, x2 - x1))))
    angles = set(float(a) for a in config.OCR_ROT_ALWAYS_DEG)
    for d in dirs:
        if abs(d) <= config.OCR_ROT_AXIS_EXCLUDE_DEG or \
                abs(abs(d) - 90) <= config.OCR_ROT_AXIS_EXCLUDE_DEG:
            continue
        b = round(d / config.OCR_ROT_BIN_DEG) * config.OCR_ROT_BIN_DEG
        angles.add(float(b))
    hist = {}
    for d in dirs:
        hist[round(d)] = hist.get(round(d), 0) + 1
    return sorted(angles), hist


def rotate_gray(gray, angle_deg):
    """整图旋转（扩画布不裁角）。返回 (rotated, M) M为原图->旋转图仿射(2x3)。

    ±90用np.rot90（无插值）；其余用cv2.warpAffine，旋转角符号约定
    与探针一致（+段向角使段向文字水平）。
    """
    H, W = gray.shape[:2]
    if angle_deg == 90:
        # np.rot90(k=1)：(x,y)->(y, W-1-x)
        M = np.array([[0.0, 1.0, 0.0], [-1.0, 0.0, W - 1.0]])
        return np.rot90(gray, 1).copy(), M
    if angle_deg == -90:
        # np.rot90(k=-1)：(x,y)->(H-1-y, x)
        M = np.array([[0.0, -1.0, H - 1.0], [1.0, 0.0, 0.0]])
        return np.rot90(gray, -1).copy(), M
    center = (W / 2.0, H / 2.0)
    M = cv2.getRotationMatrix2D(center, float(angle_deg), 1.0)
    cos, sin = abs(M[0, 0]), abs(M[0, 1])
    nW = int(H * sin + W * cos) + 2
    nH = int(H * cos + W * sin) + 2
    M[0, 2] += nW / 2.0 - center[0]
    M[1, 2] += nH / 2.0 - center[1]
    rot = cv2.warpAffine(gray, M, (nW, nH), borderValue=255)
    return rot, M


def _map_points_back(box4, M):
    """旋转图坐标 -> 原图坐标（逆仿射）。"""
    Minv = cv2.invertAffineTransform(M)
    pts = np.array(box4, dtype=np.float64)
    back = pts @ Minv[:, :2].T + Minv[:, 2]
    return [[float(a), float(b)] for a, b in back]


def text_dir_deg(box4):
    """由四点框长边算字向（度，-90~90）与长宽比。

    四点序为绕框一周：p0->p1与p2->p3为一对边，p1->p2与p3->p0为另一对；
    取较长一对的平均向量为字向。长宽比=长边均长/短边均长。
    """
    p = [np.array(q, dtype=np.float64) for q in box4]
    e1 = (p[1] - p[0] + p[2] - p[3]) / 2.0
    e2 = (p[2] - p[1] + p[3] - p[0]) / 2.0
    l1, l2 = float(np.hypot(*e1)), float(np.hypot(*e2))
    if l1 >= l2:
        vec, aspect = e1, (l1 / l2 if l2 > 0 else 1.0)
    else:
        vec, aspect = e2, (l2 / l1 if l1 > 0 else 1.0)
    ang = _norm180(math.degrees(math.atan2(vec[1], vec[0])))
    return round(ang, 1), round(aspect, 2)


def _finalize(item, source_rot_deg):
    """统一字段：重算字向（长边）/中心/AABB，标来源旋转角。"""
    box4 = item["box4"]
    xs = [q[0] for q in box4]
    ys = [q[1] for q in box4]
    ang, aspect = text_dir_deg(box4)
    return {
        "box4": [[float(a), float(b)] for a, b in box4],
        "aabb": [float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))],
        "angle_deg": ang,
        "box_aspect": aspect,
        "text": item["text"],
        "confidence": float(item["confidence"]),
        "cx": float(sum(xs) / 4),
        "cy": float(sum(ys) / 4),
        "source_rot_deg": float(source_rot_deg),
    }


def recognize_rotated(gray, angles, baseline_items):
    """基线(0°，复用阶段3结果)+各旋转角整图OCR，映射回原图合并。

    返回 (merged_items, stats)。merged_items字段同ocr_tile并多
    box_aspect/source_rot_deg；angle_deg一律长边重算。
    """
    all_items = [_finalize(it, 0.0) for it in baseline_items]
    stats = {"angles_run": [], "items_per_angle": {"0": len(all_items)}}
    for ang in angles:
        rot, M = rotate_gray(gray, ang)
        raw = ocr_tile.recognize_with_angle(rot)
        mapped = []
        for it in raw:
            it2 = dict(it)
            it2["box4"] = _map_points_back(it["box4"], M)
            mapped.append(_finalize(it2, ang))
        all_items.extend(mapped)
        stats["angles_run"].append(ang)
        stats["items_per_angle"][str(int(ang))] = len(mapped)
        print("rotOCR angle=%s items=%d" % (ang, len(mapped)), flush=True)
    merged, dstats = merge_items(all_items)
    stats.update(dstats)
    stats["merged_total"] = len(merged)
    return merged, stats


def _aabb_iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def merge_items(items):
    """同处文字去重（贪心抑制：中心距<=OCR_DEDUPE_CENTER_PX且IoU>=OCR_DEDUPE_IOU_MIN）。

    只按中心距会把上下叠排的两个真标签误并（实测IP21/IPS04），故须框
    重叠才算同一处；碎片'8'与整字'82'框重叠，仍可并。不用传递闭包
    分组：链式传递会把相邻两处真文字并成一组（实测C02经'30 g'桥被
    并入'30'组而丢失）。改贪心：按(置信,文本长,|rot|小)排序，依次保留，
    只抑制与已保留条目重叠的条目。舍弃条目全记统计。
    返回 (kept, stats)。
    """
    n = len(items)
    r2 = config.OCR_DEDUPE_CENTER_PX ** 2

    def rank(it):
        return (it["confidence"], len(it["text"]), -abs(it["source_rot_deg"]))

    order = sorted(range(n), key=lambda i: rank(items[i]), reverse=True)
    suppressed = set()
    kept, dropped_same, dropped_diff = [], [], []
    n_multi = 0
    for i in order:
        if i in suppressed:
            continue
        kept.append(items[i])
        hit = False
        for j in range(n):
            if j == i or j in suppressed:
                continue
            dx = items[i]["cx"] - items[j]["cx"]
            if dx * dx > r2:
                continue
            dy = items[i]["cy"] - items[j]["cy"]
            if dx * dx + dy * dy <= r2 and \
                    _aabb_iou(items[i]["aabb"], items[j]["aabb"]) >= config.OCR_DEDUPE_IOU_MIN:
                suppressed.add(j)
                hit = True
                rec = {"text": items[j]["text"], "confidence": items[j]["confidence"],
                       "source_rot_deg": items[j]["source_rot_deg"],
                       "cx": round(items[j]["cx"], 1), "cy": round(items[j]["cy"], 1),
                       "kept_text": items[i]["text"]}
                if items[j]["text"] == items[i]["text"]:
                    dropped_same.append(rec)
                else:
                    dropped_diff.append(rec)
        if hit:
            n_multi += 1
    kept.sort(key=lambda it: (it["cy"], it["cx"]))
    return kept, {"dedupe_groups_multi": n_multi,
                  "dropped_same_text": dropped_same,
                  "dropped_diff_text": dropped_diff}
