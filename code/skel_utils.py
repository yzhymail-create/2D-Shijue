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


def _dilate3(mask):
    """3x3 膨胀（numpy 移位实现，不引 cv2）。"""
    import numpy as np
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    out[1:, 1:] |= mask[:-1, :-1]
    out[:-1, :-1] |= mask[1:, 1:]
    out[1:, :-1] |= mask[:-1, 1:]
    out[:-1, 1:] |= mask[1:, :-1]
    return out


def _bfs_path(allowed, start, goal, forbidden_edges=None):
    """在 allowed 布尔图上 BFS 求 start→goal 最短有序路径。

    forbidden_edges：禁走的无向边集合 {(p,q),(q,p)}（边排除验
    证用，GPT 第三轮复核 P0-1）。返回 [(y,x)...]（窗口坐标，
    含起终点）或 None。"""
    if not allowed[start] or not allowed[goal]:
        return None
    prev = {start: None}
    frontier = [start]
    H, W = allowed.shape
    while frontier:
        nxt = []
        for (cy, cx) in frontier:
            if (cy, cx) == goal:
                path = []
                cur = goal
                while cur is not None:
                    path.append(cur)
                    cur = prev[cur]
                return path[::-1]
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (cy + dy, cx + dx)
                    if q in prev:
                        continue
                    if forbidden_edges and \
                            ((cy, cx), q) in forbidden_edges:
                        continue
                    if 0 <= q[0] < H and 0 <= q[1] < W and allowed[q]:
                        prev[q] = (cy, cx)
                        nxt.append(q)
        frontier = nxt
    return None


def find_path_via_zone(skel0, arc_map, zmask, a, b, pad=0,
                       exclude_arc_ids=None, alt_dev_tol_px=3.0,
                       alt_tie_len_px=2, alt_tie_dev_px=1.0):
    """同路判定（GPT 第三轮 P0-1 整改）：在原骨架 skel0 上找两桩
    经「各自原始弧 + 区内骨架像素（排除笔画弧）+ 受约束特殊点」
    连通的实际有序路径，不只给布尔值。

    特殊点（arc==0）约束（旧版整窗放开，本版收紧）：特殊像素只
    许在区内、或与两目标弧像素 8 邻接时参与连通（弧端点落脚）；
    窗口内其余特殊点不许借道。

    返回 dict：
    - ok：是否连通且路线唯一（alt_route 为真时 ok=False，多解
      待确认）；
    - path：有序路径 [(y,x)...]（全图坐标，a→b；无路径为空）；
    - path_arc_ids：路径依次经过的原始弧 ID（去重保序，不含 0）；
    - alt_route：封主路径内点后是否仍有偏离主路径 > alt_dev_tol_px
      的另一条路线（真多解；偏离内的视为骨架抖动）；
    - reason：判定说明。

    a/b：{"x","y","orig_arc_id"}（x=列、y=行）。弧 ID 缺失返回
    ok=False（拒配方向安全）。同弧（ai==aj）也走 BFS 取路径；
    窗口内追不到时 ok=True 但 path 为空、reason 注明（调用方无
    路径证据不得补线）。

    多解检查（GPT 第三轮复核 P0-1，2026-12-03 整改）：两路并行
    找备选路——①逐段封主路径内点弧（arc_seq[1:-1]）；②边排除
    验证：逐条禁走主路径的一条边再 BFS。②不依赖内点弧非空，
    arc_seq 长度 ≤2（入弧→特殊点→出弧）时同样能检出竞争路线
    （旧版此情形内点弧为空、多解检查被跳过，探针实测漏检）。
    备选路只有与主路径并列（偏离>tol、长度≤主+tie_len、弦垂
    距≤主+tie_dev）才判多解待确认；更长/更弯的绕行只记证据
    （alt_len_px/alt_max_dev_px/alt_chord_dev_px）不阻断，判据
    冻结口径不变（自家审查 Y-2）。
    """
    import numpy as np
    res = {"ok": False, "path": [], "path_arc_ids": [],
           "alt_route": False, "alt_max_dev_px": 0.0,
           "alt_len_px": None,
           "alt_chord_dev_px": None, "main_chord_dev_px": None,
           "reason": ""}
    ai, aj = a.get("orig_arc_id"), b.get("orig_arc_id")
    if ai is None or aj is None:
        res["reason"] = "弧ID缺失，拒配"
        return res
    H_img, W_img = skel0.shape
    ys, xs = np.nonzero(zmask)
    if len(ys) == 0:
        res["reason"] = "区掩膜为空"
        return res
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
    target_arc = (sub_arc == ai) | (sub_arc == aj)
    # 特殊点受约束：区内特殊点，或与两目标弧 8 邻接的特殊点
    special_allowed = (sub_arc == 0) & (sub_zone | _dilate3(target_arc))
    allowed = sub_skel & (zone_allowed | target_arc | special_allowed)
    start = (a["y"] - y0, a["x"] - x0)
    goal = (b["y"] - y0, b["x"] - x0)
    if not (0 <= start[0] < allowed.shape[0]
            and 0 <= start[1] < allowed.shape[1]
            and 0 <= goal[0] < allowed.shape[0]
            and 0 <= goal[1] < allowed.shape[1]):
        res["reason"] = "桩在窗口外"
        return res
    allowed[start] = True
    allowed[goal] = True
    path = _bfs_path(allowed, start, goal)
    if path is None:
        if ai == aj:
            res["ok"] = True
            res["reason"] = "同原始弧，窗口内未追踪到路径（无路径证据）"
            return res
        res["reason"] = "允许掩膜内不连通"
        return res
    full_path = [(int(y + y0), int(x + x0)) for (y, x) in path]
    arc_seq = []
    for (y, x) in path:
        v = int(sub_arc[y, x])
        if v >= 1 and (not arc_seq or arc_seq[-1] != v):
            arc_seq.append(v)
    # 多路径唯一性：通道定义为最短骨架路径。两路找备选路：
    # ①逐段封掉主路径的区内弧（不封两端入/出弧，分叉特殊点
    # 保持可走）；②边排除验证（GPT 第三轮复核 P0-1）：逐条禁
    # 走主路径的一条边再找路——不依赖内点弧非空，arc_seq 长度
    # ≤2 时同样检出竞争路线（共享弧段后分离的路线靠禁走分离
    # 段上的边显形）。备选路只有与主路径并列才算真多解（待确
    # 认）：偏离主路径 > alt_dev_tol_px，且长度 <= 主路径+
    # alt_tie_len_px，且弦垂距 <= 主路径+alt_tie_dev_px（两条
    # 等长等直的平行股）。更长或更弯的绕行（详图笔画贴线绕行）
    # 只记证据不阻断。
    alt = False
    alt_max_dev = 0.0
    alt_chord_dev = None
    alt_len = None
    main_chord_dev = path_chord_deviation(full_path)
    main_pts = np.array(path, dtype=float)

    def _eval_alt(alt_path):
        nonlocal alt, alt_max_dev, alt_chord_dev, alt_len
        if alt_path is None or alt:
            return
        alt_pts = np.array(alt_path, dtype=float)
        d2 = ((alt_pts[:, None, :] - main_pts[None, :, :]) ** 2)
        max_dev = float(np.sqrt(d2.sum(axis=2).min(axis=1)).max())
        this_chord_dev = path_chord_deviation(
            [(int(y + y0), int(x + x0)) for (y, x) in alt_path])
        if alt_len is None or len(alt_path) < alt_len:
            alt_len = len(alt_path)
        if max_dev > alt_max_dev:
            alt_max_dev = max_dev
            alt_chord_dev = this_chord_dev
        if max_dev > alt_dev_tol_px and \
                len(alt_path) <= len(path) + alt_tie_len_px and \
                this_chord_dev <= main_chord_dev + alt_tie_dev_px:
            alt = True

    interior_arcs = arc_seq[1:-1] if len(arc_seq) > 2 else []
    for block_arc in interior_arcs:
        if alt:
            break
        blocked = allowed & (sub_arc != block_arc)
        blocked[start] = True
        blocked[goal] = True
        _eval_alt(_bfs_path(blocked, start, goal))
    if not alt:
        for k in range(len(path) - 1):
            e = (path[k], path[k + 1])
            _eval_alt(_bfs_path(allowed, start, goal,
                                forbidden_edges={e, (e[1], e[0])}))
            if alt:
                break
    res["path"] = full_path
    res["path_arc_ids"] = arc_seq
    res["alt_route"] = bool(alt)
    res["alt_max_dev_px"] = round(alt_max_dev, 2)
    res["alt_len_px"] = alt_len
    res["alt_chord_dev_px"] = (round(alt_chord_dev, 2)
                               if alt_chord_dev is not None else None)
    res["main_chord_dev_px"] = round(main_chord_dev, 2)
    res["ok"] = not alt
    res["reason"] = "区内存在多条路线（非唯一）" if alt else "唯一路线连通"
    return res


def same_path_via_zone(skel0, arc_map, zmask, a, b, pad=0,
                       exclude_arc_ids=None):
    """兼容封装（旧签名，返回 bool）：内部走 find_path_via_zone。

    注意口径已随 GPT 第三轮 P0-1 收紧：特殊点不再整窗放开，
    多路线时返回 False。需要路径证据请用 find_path_via_zone。"""
    return find_path_via_zone(
        skel0, arc_map, zmask, a, b, pad=pad,
        exclude_arc_ids=exclude_arc_ids)["ok"]


def select_unique_pairs(candidates, margin):
    """候选配对唯一性筛选（GPT 第三轮 P0-1：多入口/出口显式算
    配对，唯一才过，多解待确认）。

    candidates: [(i, j, score)]，i/j 为桩下标，score 为配对分
    （已通过同路硬约束+几何评分）。按分降序贪心：取最高分对，
    与任一共享端点的次优候选分差 < margin 时判多解——两端点
    进 ambiguous 且不再参与后续配对；分差达标才 chosen。
    返回 (chosen, ambiguous)：chosen=[(i,j,score)]，
    ambiguous=set(下标)。无候选时都为空（无解）。"""
    order = sorted(candidates, key=lambda t: -t[2])
    used = set()
    chosen = []
    ambiguous = set()
    for (i, j, s) in order:
        if i in used or j in used:
            continue
        second = 0.0
        for (i2, j2, s2) in order:
            if (i2, j2) == (i, j):
                continue
            if i2 in used or j2 in used:
                continue
            if i2 in (i, j) or j2 in (i, j):
                second = max(second, s2)
        if s - second < margin:
            ambiguous.add(i)
            ambiguous.add(j)
            used.add(i)
            used.add(j)
        else:
            chosen.append((i, j, s))
            used.add(i)
            used.add(j)
    return chosen, ambiguous


def path_chord_deviation(path):
    """有序路径对起终点弦线的最大垂距（px）。path=[(y,x)...]。

    GPT 第三轮 P0-2：弦线简化只许在实测垂距达标时用。路径不足
    3 点或弦长为 0 时返回 0.0。"""
    import math
    if len(path) < 3:
        return 0.0
    (y0, x0), (y1, x1) = path[0], path[-1]
    vx, vy = x1 - x0, y1 - y0
    L = math.hypot(vx, vy)
    if L == 0:
        return 0.0
    return max(abs((x - x0) * vy - (y - y0) * vx) / L
               for (y, x) in path)


def path_chord_metrics(path):
    """弦线简化三判据量测（GPT 第三轮复核 P0-2）。path=[(y,x)...]。

    返回 dict：
    - max_dev_px：路径点到起终点**有限线段**的最大距离（px，
      投影钳制到 [0,弦长]，端点外按到端点距离算）；
    - len_ratio：路径折线长/弦长（弦长 0 时为 inf）；
    - proj_backtrack_px：投影沿弦方向的最大回退量（px，运行
      最大值减当前投影的最大落差；单调时为 0）；
    - chord_len_px：弦长；
    - has_repeat：路径点是否重复（环路/自交）。"""
    import math
    m = {"max_dev_px": 0.0, "len_ratio": float("inf"),
         "proj_backtrack_px": 0.0, "chord_len_px": 0.0,
         "has_repeat": False}
    if len(path) < 2:
        return m
    m["has_repeat"] = len(set(path)) != len(path)
    (y0, x0), (y1, x1) = path[0], path[-1]
    vx, vy = x1 - x0, y1 - y0
    L = math.hypot(vx, vy)
    m["chord_len_px"] = L
    plen = sum(math.hypot(path[i + 1][0] - path[i][0],
                          path[i + 1][1] - path[i][1])
               for i in range(len(path) - 1))
    if L == 0:
        return m
    m["len_ratio"] = plen / L
    ux, uy = vx / L, vy / L
    max_dev = 0.0
    run_max = 0.0
    backtrack = 0.0
    for (y, x) in path:
        t = (x - x0) * ux + (y - y0) * uy
        tc = min(max(t, 0.0), L)
        d = math.hypot(x - (x0 + ux * tc), y - (y0 + uy * tc))
        max_dev = max(max_dev, d)
        run_max = max(run_max, t)
        backtrack = max(backtrack, run_max - t)
    m["max_dev_px"] = max_dev
    m["proj_backtrack_px"] = backtrack
    return m


def chord_simplify_ok(path, max_dev_px, max_len_ratio,
                      max_backtrack_px, min_chord_len_px):
    """弦线简化三判据（GPT 第三轮复核 P0-2）：垂距+长弦比+投影
    单调同达标才许用弦线替代真实路径；退化（弦长过短/路径含
    重复点环路）禁简化。返回 (ok, metrics, reason)。阈值由调用
    方从 config 传入（名称只在 config 定义）。"""
    m = path_chord_metrics(path)
    if m["chord_len_px"] < min_chord_len_px:
        return False, m, "弦长过短（退化），禁简化"
    if m["has_repeat"]:
        return False, m, "路径含重复点（环路），禁简化"
    if m["max_dev_px"] > max_dev_px:
        return False, m, "垂距超限"
    if m["len_ratio"] > max_len_ratio:
        return False, m, "路径长/弦长比超限（绕行/回折）"
    if m["proj_backtrack_px"] > max_backtrack_px:
        return False, m, "投影回退超限（回折）"
    return True, m, "三判据达标，可弦线简化"
