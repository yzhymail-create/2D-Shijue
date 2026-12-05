# -*- coding: utf-8 -*-
"""空间索引候选召回（2026-12-05，GPT 方案审核 P0-1/P0-2 处置）。

只替换候选召回，不改后续 evidence/compatible/成组/裁决口径。
点索引与弧 bbox 索引分开定义；旧全对扫描保留为 oracle
（brute_* 函数），对照测试要求新旧候选集合完全相等
（code/test_spatial_index.py）。

等价性要点（详见 docs/拼接候选枚举与空间索引等价性说明.md）：
- 点：格边长 = 召回容差 tol；查询点所在格及其 8 邻格，凡
  距离 <=tol 的点对必落在这 3x3 格内（坐标差 <=tol<=格边长，
  格号差至多 1）。候选再过精确距离判据，集合与全对扫描相等。
- 弧 bbox：召回判据是两 bbox 间隙 <=tol（任一轴间隙 >tol 排除）。
  插入时把 bbox 按 tol 扩展后登记到所有覆盖格，查询时用未扩展
  bbox 的覆盖格取候选（超集），再过与旧代码逐字相同的间隙
  判据过滤；长弧跨多格靠集合去重，候选对规范化 (min,max) 排序。
"""
import math


def _cell(v, cell):
    return int(math.floor(v / cell))


def point_candidate_pairs(points, tol, tiles=None):
    """点候选对：dist<=tol（tiles 给定时再加跨 tile 互斥）。

    points: [(x,y), ...]；返回排序后的 [(i,j), ...]（i<j）。
    """
    n = len(points)
    if tol <= 0 or n < 2:
        return brute_point_candidate_pairs(points, tol, tiles)
    cell = float(tol)
    grid = {}
    for idx, (x, y) in enumerate(points):
        grid.setdefault((_cell(x, cell), _cell(y, cell)), []).append(idx)
    pairs = set()
    for i, (x, y) in enumerate(points):
        cx, cy = _cell(x, cell), _cell(y, cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((cx + dx, cy + dy), ()):
                    if j <= i:
                        continue
                    if tiles is not None and tiles[i] == tiles[j]:
                        continue
                    qx, qy = points[j]
                    if math.hypot(x - qx, y - qy) <= tol:
                        pairs.add((i, j))
    return sorted(pairs)


def brute_point_candidate_pairs(points, tol, tiles=None):
    """oracle：旧全对扫描（点）。"""
    pairs = []
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if tiles is not None and tiles[i] == tiles[j]:
                continue
            if math.hypot(points[i][0] - points[j][0],
                          points[i][1] - points[j][1]) <= tol:
                pairs.append((i, j))
    return pairs


def _bbox_gap_ok(ba, bb, tol):
    """与 stitch_pilot 弧召回逐字相同的间隙判据。"""
    return not (ba[2] < bb[0] - tol or bb[2] < ba[0] - tol
                or ba[3] < bb[1] - tol or bb[3] < ba[1] - tol)


def bbox_candidate_pairs(bboxes, tol, tiles=None):
    """bbox 候选对：间隙 <=tol（tiles 给定时再加跨 tile 互斥）。

    bboxes: [[x0,y0,x1,y1], ...]；返回排序后的 [(i,j), ...]。
    """
    n = len(bboxes)
    if n < 2:
        return []
    if tol < 0:
        # 负 tol 时扩展登记会漏召回（审查 2026-12-05 🟡-1 实测），
        # 回退 oracle；生产路径 tol 恒 >=0，此为防御。
        return brute_bbox_candidate_pairs(bboxes, tol, tiles)
    # 格边长取 tol 与 bbox 尺度的折中：正确性不依赖格边长
    # （插入扩展 tol 后登记全部覆盖格、查询取全部覆盖格，
    # 候选必为超集，再精确过滤），只影响性能。
    cell = float(tol) if tol > 0 else 1.0
    grid = {}
    for idx, b in enumerate(bboxes):
        x0, x1 = _cell(b[0] - tol, cell), _cell(b[2] + tol, cell)
        y0, y1 = _cell(b[1] - tol, cell), _cell(b[3] + tol, cell)
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                grid.setdefault((cx, cy), []).append(idx)
    pairs = set()
    for i, b in enumerate(bboxes):
        x0, x1 = _cell(b[0], cell), _cell(b[2], cell)
        y0, y1 = _cell(b[1], cell), _cell(b[3], cell)
        cand = set()
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                cand.update(grid.get((cx, cy), ()))
        for j in cand:
            if j <= i:
                continue
            if tiles is not None and tiles[i] == tiles[j]:
                continue
            if _bbox_gap_ok(b, bboxes[j], tol):
                pairs.add((i, j))
    return sorted(pairs)


def brute_bbox_candidate_pairs(bboxes, tol, tiles=None):
    """oracle：旧全对扫描（bbox 间隙判据）。"""
    pairs = []
    for i in range(len(bboxes)):
        for j in range(i + 1, len(bboxes)):
            if tiles is not None and tiles[i] == tiles[j]:
                continue
            if _bbox_gap_ok(bboxes[i], bboxes[j], tol):
                pairs.append((i, j))
    return pairs
