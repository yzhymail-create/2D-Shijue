# -*- coding: utf-8 -*-
"""Q5~Q11 语义定版纯函数（2026-12-05 用户语音看图定，需求 v8）。

只做判据与切段的纯计算，不读图、不读 DXF、不改输入：
- judge_n_node：Q5 节点条件（线汇合/交叉在一起的点；带 N 编号的
  度数2点保留作分段点，如 N58/N7；无编号度数2是过路点）。
- find_cut_index / split_arc_pixels：IPS（Q8）/卡扣（Q9）分段点
  在弧像素链上的切点定位与切分（太远/太近弧端不切）。
- is_segment_point_label：IPS/C 编号是否为分段点（C1 包覆物代码
  例外，Q1）。
- length_caliber：Q11 口径（两点间段长、mm；端头余量未确认，
  确定长度不自动放行）。

参数全在 config.py。逐例依据：docs/Q5Q11逐例真值表_20261205.md。
"""
import math

import config


def judge_n_node(degree, has_n_label):
    """Q5 节点判断。返回 dict(is_node, kind, reason)。

    degree：该点关联弧数（骨架/逻辑图度数）。
    has_n_label：是否有 Nxx 编号（OCR 绑定或 N 锚点）。
    判据（用户 2026-12-05 定）：线汇合/交叉在一起（degree>=3）是
    节点；degree==2 且带 N 编号保留作分段点（N58/N7）；degree==2
    无编号是过路点（图面合并、数据保留）；degree<=1 无编号不是
    节点。坐标口径不在本函数（这张图汇合点在圆心取圆心，由调用方
    按锚点中心记录）。"""
    if degree >= 3 and config.SEM_Q5_CONVERGENCE_NODE:
        return {"is_node": True, "kind": "分支点",
                "reason": "线汇合/交叉在一起（度数>=3），Q5"}
    if degree == 2 and has_n_label and config.SEM_N_DEGREE2_RETAIN:
        return {"is_node": True, "kind": "分段点",
                "reason": "带N编号度数2保留作分段点（N58/N7），Q5"}
    if degree == 2:
        return {"is_node": False, "kind": "过路点",
                "reason": "度数2无编号，图面合并数据保留（R5）"}
    if has_n_label:
        # Q5 只定了度数>=3 汇合与度数2保留；度数<=1 带 N 编号
        # 无真值例，不判分段点，待人工确认（审查🟡-4）。
        return {"is_node": False, "kind": "待确认",
                "reason": "带N编号但度数<=1，Q5未覆盖，待人工确认"}
    return {"is_node": False, "kind": "非节点",
            "reason": "度数<=1且无编号"}


def is_segment_point_label(category, normalized):
    """IPS/C 编号是否为分段点（Q8/Q9）。C1 是包覆物代码（Q1）例外。"""
    if category == "IPS":
        return bool(config.SEM_IPS_SEGMENT_POINT)
    if category == "C":
        if normalized in config.SEM_COVER_CODES_NO_CUT:
            return False
        return bool(config.SEM_CLIP_SEGMENT_POINT)
    return False


def _bfs_dist(pset, src):
    dist = {src: 0}
    frontier = [src]
    while frontier:
        nxt = []
        for (y, x) in frontier:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in pset and q not in dist:
                        dist[q] = dist[(y, x)] + 1
                        nxt.append(q)
        frontier = sorted(nxt)
    return dist


def arc_pixels_connected(pixels):
    """像素集是否单连通域（8 邻域）。断链弧不切（审查🟡R-1）。"""
    pts = [tuple(p) for p in pixels]
    if len(pts) <= 1:
        return True
    return len(_bfs_dist(set(pts), pts[0])) == len(set(pts))


def order_arc_pixels(pixels, start_xy=None):
    """把弧像素集按路径顺序排成链（顺序无关，审查🔴-2）。

    生产像素是 np.nonzero 光栅序、bind2 合并弧更是无序拼接，
    按下标切会串段。本函数用像素图距离排序。方向锚定弧端
    （审查🔴R-1）：start_xy=(x,y) 为弧 k1 端节点坐标时，以距
    它最近的像素为链头 BFS 排序，保证切后 pa 恒属 k1 侧；
    不给 start_xy 时双 BFS 找最远端为链头（方向任意，仅供
    无端点信息处）。断链/孤立像素排末尾不丢。确定性排序。"""
    pts = [tuple(p) for p in pixels]
    if len(pts) <= 2:
        return pts
    pset = set(pts)
    if start_xy is not None:
        sx, sy = start_xy
        end_a = min(sorted(pset), key=lambda p: (p[1] - sx) ** 2 + (p[0] - sy) ** 2)
    else:
        d0 = _bfs_dist(pset, pts[0])
        end_a = max(sorted(d0), key=lambda p: d0[p])
    da = _bfs_dist(pset, end_a)
    return sorted(pts, key=lambda p: (da.get(p, 1 << 30), p))


def find_cut_index(pixels, cx, cy, tol_px, end_margin_px=None, start_xy=None):
    """弧像素链上距 (cx,cy) 最近的像素下标。返回 (idx, dist) 或 None。

    pixels 为 [(y,x),...]（与 trace/bind 链同格式，可无序）。
    先 order_arc_pixels 沿路径排序再定位（start_xy 锚 k1 端），
    idx 为排序后下标（split_arc_pixels 同口径）。断链（多连通
    域）不切（审查🟡R-1）。dist>tol_px 或 idx 太近弧端时不切。"""
    if end_margin_px is None:
        end_margin_px = config.SEM_CUT_END_MARGIN_PX
    if not pixels:
        return None
    if not arc_pixels_connected(pixels):
        return None
    ordered = order_arc_pixels(pixels, start_xy=start_xy)
    best_i, best_d2 = None, None
    for i, (y, x) in enumerate(ordered):
        d2 = (x - cx) ** 2 + (y - cy) ** 2
        if best_d2 is None or d2 < best_d2:
            best_i, best_d2 = i, d2
    dist = math.sqrt(best_d2)
    if dist > tol_px:
        return None
    if best_i < end_margin_px or best_i > len(ordered) - 1 - end_margin_px:
        return None
    return best_i, round(dist, 1)


def split_arc_pixels(pixels, idx, start_xy=None):
    """在 idx 处切弧像素链为两段（切点像素两段共享，与 trace4 同式）。

    idx 为 order_arc_pixels 排序后的下标（find_cut_index 同口径，
    start_xy 须与定位时一致）；本函数内部同法排序，保证无序
    输入也切在路径两侧且 pa 属 start_xy（k1）侧。"""
    ordered = order_arc_pixels(pixels, start_xy=start_xy)
    return ordered[:idx + 1], ordered[idx:]


def length_caliber():
    """Q11 长度口径。端头余量未确认前确定长度不自动放行（R42）。"""
    return {
        "unit": config.LENGTH_UNIT,
        "caliber": config.LENGTH_CALIBER,
        "end_allowance_confirmed": config.LENGTH_END_ALLOWANCE_CONFIRMED,
        "determined_allowed": bool(config.LENGTH_END_ALLOWANCE_CONFIRMED),
        "max_status": "候选绑定" if not config.LENGTH_END_ALLOWANCE_CONFIRMED
        else "待人工确认转换",
        "basis": "Q11已定2026-12-05：数字=两点间段长、单位mm；"
                 "含不含端头余量未确认，转确定须人工确认（R42）",
    }
