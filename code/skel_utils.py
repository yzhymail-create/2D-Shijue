# -*- coding: utf-8 -*-
"""骨架小工具（公共函数，只此一处定义）。

arc_len_from 原在 run_practice1/run_practice2/run_random_tile 三处
各有一份拷贝，且访问 skel[q] 前不查边界：端点贴图像边缘时 q 可为
负下标，numpy 负索引回绕到对边读错像素（GPT 综合审核 §3.5，
2026-12-03 整改）。现抽到此处统一修复：索引前查 0<=y<H、0<=x<W。
自测见 code/test_arc_len_bounds.py（四边/四角）。

2026-12-03 GPT v2 P0-2 整改：walk_arc 原为 BFS 前沿推进，deg2 中
点起步时点列双向交错（实测 96/101 步不相邻）、终点后写覆盖，
切线采样会偏。现改为有序单弧追踪（trace_arc_ordered）：沿骨架
逐点走、每步只走未走过的唯一续行邻居，遇分支（多个候选邻居或
度数>=3）即停并记录全部分支邻居；deg2 起步时两侧分开走、各自
有序。walk_arc 保留旧签名作兼容封装（取最长一侧点列、长度为
两侧合计仅当单侧时与旧口径一致；新代码请用 trace_arc_ordered）。
自测见 code/test_walk_ordered.py。
"""

_DIRS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0),
         (1, 1)]


def _neighbors(skel, p, blocked):
    H, W = skel.shape
    y, x = p
    out = []
    for dy, dx in _DIRS:
        qy, qx = y + dy, x + dx
        if not (0 <= qy < H and 0 <= qx < W):
            continue
        q = (qy, qx)
        if skel[q] == 0:
            continue
        if blocked is not None and blocked[q]:
            continue
        out.append(q)
    return out


def _walk_one_side(skel, deg, start, first, cap, blocked):
    """从 start 朝 first 方向单向有序走。返回 side dict：
    path（含 start 起、逐点相邻）、length（步数=start 之外点数）、
    end_type、end、branch_neighbors（停在分支时全部分支邻居）。"""
    path = [start]
    in_path = {start}
    prev = start
    cur = first
    branch = []
    end_type = "cap"
    end = start
    while True:
        if len(path) - 1 >= cap:
            end_type = "cap"
            end = path[-1]
            break
        path.append(cur)
        in_path.add(cur)
        d = int(deg[cur])
        if d == 1:
            end_type = "endpoint"
            end = cur
            break
        cands = [q for q in _neighbors(skel, cur, blocked)
                 if q not in in_path]
        if not cands:
            end_type = "deadend"
            end = cur
            break
        if len(cands) > 1:
            # 多个续行候选：先排除 8 连通斜邻捷径——弯角/分支点
            # 旁的斜邻像素与正交续行像素同为候选，且斜邻与正交
            # 像素相邻（三角捷径）。唯一正交步且其余候选都与它
            # 相邻时走正交步；否则是真分支，停并记录全部分支
            # 邻居，不猜。（注：deg 按 8 邻域数，弯角旁像素 deg
            # 可达 3，不能只凭 deg>=3 停。）
            ortho = [q for q in cands
                     if abs(q[0] - cur[0]) + abs(q[1] - cur[1]) == 1]
            shortcut = len(ortho) == 1 and all(
                max(abs(q[0] - ortho[0][0]), abs(q[1] - ortho[0][1])) == 1
                for q in cands if q != ortho[0])
            if not shortcut or (d >= 3 and int(deg[ortho[0]]) >= 3):
                # 非捷径，或当前像素与正交续行像素同为 deg>=3
                # （分支簇从当前像素起，旧边界自测口径）→ 停
                end_type = "junction"
                end = cur
                branch = cands
                break
            cands = ortho
        prev, cur = cur, cands[0]
    return {"path": path, "length": len(path) - 1, "end_type": end_type,
            "end": end, "branch_neighbors": branch}


def trace_arc_ordered(skel, deg, start, cap=4000, blocked=None):
    """有序单弧追踪。从 start 出发：

    - deg(start)==1：只走一侧；
    - deg(start)==2：两侧分开走（sides 两条，各自有序）；
    - deg(start)>=3：不走，end_type=junction，branch_neighbors
      为全部邻居；
    - deg(start)==0：孤立像素，end_type=deadend。

    返回 dict：{start, start_deg, sides:[side...], end_type, end,
    total_length}。end_type/end 取最长一侧（兼容旧口径用）；新
    代码应直接用 sides。索引前查边界，不回绕。
    """
    H, W = skel.shape
    sy, sx = start
    if not (0 <= sy < H and 0 <= sx < W) or skel[start] == 0:
        return {"start": start, "start_deg": 0, "sides": [],
                "end_type": "out_of_bounds", "end": start,
                "total_length": 0}
    sd = int(deg[start])
    nbrs = _neighbors(skel, start, blocked)
    sides = []
    if sd >= 3:
        sides = [{"path": [start], "length": 0, "end_type": "junction",
                  "end": start, "branch_neighbors": nbrs}]
    elif sd == 0 or not nbrs:
        sides = [{"path": [start], "length": 0, "end_type": "deadend",
                  "end": start, "branch_neighbors": []}]
    else:
        for first in nbrs:
            sides.append(_walk_one_side(skel, deg, start, first, cap,
                                        blocked))
    longest = max(sides, key=lambda s: s["length"])
    return {"start": start, "start_deg": sd, "sides": sides,
            "end_type": longest["end_type"], "end": longest["end"],
            "total_length": sum(s["length"] for s in sides)}


def walk_arc(skel, deg, start, cap=4000, blocked=None):
    """兼容封装（旧签名）：返回 (长度, 终点类型, 终点, 路径点列)。

    点列为最长一侧的有序点列（逐点相邻，不再交错）；长度为
    两侧合计（deg2 起步时与旧 BFS 口径一致，deg1 起步即单侧）。
    终点为最长一侧终点。索引前查边界，不回绕。"""
    r = trace_arc_ordered(skel, deg, start, cap=cap, blocked=blocked)
    if not r["sides"]:
        return 0, r["end_type"], r["end"], []
    longest = max(r["sides"], key=lambda s: s["length"])
    return r["total_length"], longest["end_type"], longest["end"], \
        longest["path"]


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


def build_arc_table(skel, deg, blocked=None):
    """骨架弧段表：把骨架按「特殊点（度数!=2）之间的 deg2 链」
    分段编号。返回 (arc_id_map, arcs)：

    - arc_id_map: 与 skel 同尺寸 int32 数组，骨架像素处为弧 ID
      （>=1），特殊点像素为 0，非骨架为 -1；
    - arcs: {arc_id: {"pixels": [(y,x)...]（有序）, "end_a": 特殊点
      或 None, "end_b": ..., "length": 链内像素数}}。纯环（整连
      通域无特殊点）整环为一条弧，end_a/end_b 为 None。

    用途：断口桩绑定原始弧 ID（GPT v2 P0-1）。同一条原始弧被
    卡扣区切断时，两侧断口桩在原骨架上同属一条弧。"""
    import numpy as np
    H, W = skel.shape
    arc_map = np.full((H, W), -1, dtype=np.int32)
    ys, xs = np.nonzero(skel > 0)
    special = set()
    for y, x in zip(ys.tolist(), xs.tolist()):
        if int(deg[y, x]) != 2:
            special.add((y, x))
            arc_map[y, x] = 0
    arcs = {}
    next_id = 1
    visited = set()

    def chain_from(seed, prev):
        """从 seed（deg2）沿链走（prev 为来路像素或 None），返回
        (有序像素列, 末端特殊点或 None)。"""
        chain = []
        cur, p = seed, prev
        while True:
            chain.append(cur)
            visited.add(cur)
            cands = [q for q in _neighbors(skel, cur, blocked)
                     if q != p and q not in visited]
            nxt_special = [q for q in cands if q in special]
            nxt_chain = [q for q in cands if q not in special]
            if nxt_special:
                return chain, nxt_special[0]
            if not nxt_chain:
                return chain, None
            if len(nxt_chain) > 1:
                return chain, None  # 8连通捷径，链在此截断
            p, cur = cur, nxt_chain[0]

    # 从特殊点出发的链
    for sp in sorted(special):
        for nb in _neighbors(skel, sp, blocked):
            if nb in special or nb in visited:
                continue
            chain, end_b = chain_from(nb, sp)
            aid = next_id
            next_id += 1
            for q in chain:
                arc_map[q] = aid
            arcs[aid] = {"pixels": chain, "end_a": sp, "end_b": end_b,
                         "length": len(chain)}
    # 纯环/无特殊点的剩余链
    for y, x in zip(ys.tolist(), xs.tolist()):
        p = (y, x)
        if p in special or p in visited:
            continue
        chain, end_b = chain_from(p, None)
        aid = next_id
        next_id += 1
        for q in chain:
            arc_map[q] = aid
        arcs[aid] = {"pixels": chain, "end_a": None, "end_b": end_b,
                     "length": len(chain)}
    return arc_map, arcs


def same_path_via_zone(skel0, arc_map, zmask, a, b, pad=0,
                       exclude_arc_ids=None):
    """同路硬约束（GPT v2 P0-1）：在原骨架 skel0 上，两桩只经
    「各自的原始弧 + 区内骨架像素 + 窗口内特殊点像素（弧端点，
    arc==0）」能连通才算同一条原始路径。

    skel0 里卡扣笔画会在路径上造分支点把一条弧切成多段，故不能
    只比弧 ID 相等；平行双线在区内不相触，跨线配对在此被拒。

    exclude_arc_ids：已分类卡扣笔画桩的原始弧 ID 集合（自家审查
    Y-2，2026-12-03）。区内允许像素排除这些弧，防止一笔卡扣笔画
    在区内同时触到两条平行路径线时 BFS 借笔画过桥误配。特殊点
    像素（arc==0）仍允许，但笔画链像素被排除后过不了桥（笔画
    触线处的分支点只能落脚、走不进笔画链）。

    a/b：{"x","y","orig_arc_id"}（x=列、y=行，与 run_channel_fix
    桩 dict 同口径）。BFS 限区 bbox 外扩 pad 窗口。弧 ID 缺失
    （None）返回 False（拒配方向安全）。
    """
    import numpy as np
    ai, aj = a.get("orig_arc_id"), b.get("orig_arc_id")
    if ai is None or aj is None:
        return False
    if ai == aj:
        return True
    H_img, W_img = skel0.shape
    ys, xs = np.nonzero(zmask)
    if len(ys) == 0:
        return False
    y0 = max(int(ys.min()) - pad, 0)
    y1 = min(int(ys.max()) + pad + 1, H_img)
    x0 = max(int(xs.min()) - pad, 0)
    x1 = min(int(xs.max()) + pad + 1, W_img)
    sub_skel = skel0[y0:y1, x0:x1] > 0
    sub_arc = arc_map[y0:y1, x0:x1]
    sub_zone = zmask[y0:y1, x0:x1]
    if exclude_arc_ids:
        excluded = np.isin(sub_arc, list(exclude_arc_ids))
        zone_allowed = sub_zone & ~excluded
    else:
        zone_allowed = sub_zone
    allowed = sub_skel & (zone_allowed | (sub_arc == ai) |
                          (sub_arc == aj) | (sub_arc == 0))
    start = (a["y"] - y0, a["x"] - x0)
    goal = (b["y"] - y0, b["x"] - x0)
    if not (0 <= start[0] < allowed.shape[0]
            and 0 <= start[1] < allowed.shape[1]
            and 0 <= goal[0] < allowed.shape[0]
            and 0 <= goal[1] < allowed.shape[1]):
        return False
    allowed[start] = True
    allowed[goal] = True
    seen = {start}
    frontier = [start]
    while frontier:
        nxt = []
        for (cy, cx) in frontier:
            if (cy, cx) == goal:
                return True
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (cy + dy, cx + dx)
                    if q in seen:
                        continue
                    if 0 <= q[0] < allowed.shape[0] and \
                            0 <= q[1] < allowed.shape[1] and \
                            allowed[q]:
                        seen.add(q)
                        nxt.append(q)
        frontier = nxt
    return False
