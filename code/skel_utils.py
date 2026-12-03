# -*- coding: utf-8 -*-
"""骨架小工具（公共函数，只此一处定义）。

arc_len_from 原在 run_practice1/run_practice2/run_random_tile 三处
各有一份拷贝，且访问 skel[q] 前不查边界：端点贴图像边缘时 q 可为
负下标，numpy 负索引回绕到对边读错像素（GPT 综合审核 §3.5，
2026-12-03 整改）。现抽到此处统一修复：索引前查 0<=y<H、0<=x<W。
自测见 code/test_arc_len_bounds.py（四边/四角）。
"""


def arc_len_from(skel, deg, ep, cap):
    """从端点 ep=(y,x) 沿骨架走（只走度数2像素）到分支/另一端点
    的长度（像素数，上限 cap）。skel/deg 为同尺寸数组（skel>0 为
    骨架像素）。越界邻居一律跳过，不回绕。"""
    H, W = skel.shape
    ey, ex = ep
    if not (0 <= ey < H and 0 <= ex < W):
        return 0
    seen = {ep}
    frontier = [ep]
    n = 0
    while frontier and n < cap:
        nxt = []
        for (y, x) in frontier:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    qy, qx = y + dy, x + dx
                    if not (0 <= qy < H and 0 <= qx < W):
                        continue
                    q = (qy, qx)
                    if q in seen or skel[q] == 0:
                        continue
                    seen.add(q)
                    n += 1
                    if deg[q] == 2:
                        nxt.append(q)
        frontier = nxt
    return n


def walk_arc(skel, deg, start, cap=4000, blocked=None):
    """从 start 沿骨架走（只走度数2像素），返回
    (长度, 终点类型, 终点(y,x), 路径点列)。

    终点类型：endpoint（度数1）/ junction（度数>=3）/ cap（达上限）/
    deadend（无度数2续行）。blocked 为 bool 数组，True 处不可走
    （如卡扣区内部）。索引前查边界，不回绕。
    注：同一 BFS 层出现多个非度数2邻居时，终点取任一（后写覆盖）；
    path 按 BFS 前沿顺序追加，斜向步进时点序可能交错，切线采样
    偶有偏差（本轮切线全轴向，未触发）。"""
    H, W = skel.shape
    sy, sx = start
    if not (0 <= sy < H and 0 <= sx < W):
        return 0, "out_of_bounds", start, []
    seen = {start}
    frontier = [start]
    path = [start]
    n = 0
    end_type = "cap"
    end = start
    while frontier and n < cap:
        nxt = []
        for (y, x) in frontier:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    qy, qx = y + dy, x + dx
                    if not (0 <= qy < H and 0 <= qx < W):
                        continue
                    q = (qy, qx)
                    if q in seen or skel[q] == 0:
                        continue
                    if blocked is not None and blocked[q]:
                        continue
                    seen.add(q)
                    n += 1
                    if deg[q] == 2:
                        nxt.append(q)
                        path.append(q)
                    else:
                        end_type = "endpoint" if deg[q] == 1 else "junction"
                        end = q
        frontier = nxt
    if not frontier and end_type == "cap":
        end_type = "deadend"
    return n, end_type, end, path
