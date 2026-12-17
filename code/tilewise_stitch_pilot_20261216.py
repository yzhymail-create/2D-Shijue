# -*- coding: utf-8 -*-
"""逐块拼接 2x2 试点（2026-12-16）：几何走向层。
纯视觉：只读图块渲染 PNG 像素，不读 DXF 实体。
每块独立提取内边界跨界点；重叠带骨架连通性作匹配证据；
边界检查 7 项；A->B->C->D 与 A->C->B->D 两顺序对照；锁定/歧义清单。
"""
import hashlib, json, math
from pathlib import Path
import numpy as np
# PIL / scikit-image / scipy 只在 init_data()/main() 内导入：
# 模块导入无副作用，纯函数可被回归测试直接调用（2026-12-16 GPT P1-2）。

ROOT = Path(__file__).resolve().parent.parent
PX = 8.0
TILES = {"A": "T_r00_c00", "B": "T_r00_c01", "C": "T_r01_c00", "D": "T_r01_c01"}
BBOX = {"A": (25550, 850, 25950, 1150), "B": (25890, 850, 26290, 1150),
        "C": (25550, 654, 25950, 954), "D": (25890, 654, 26290, 954)}
OUT = ROOT / "qa" / "tilewise_pilot_20261216"

# ---------- 容差标定（2026-12-17 GPT 锁定判据裁定：重新标定，依据入 manifest） ----------
# 不拍脑袋：每项给出几何/量测依据与本试点实测分布，结论对阈值在
# 实测间隔内的取值不敏感（方向差实测只有 <=0.9 度与 >=89 度两簇）。
MATCH_WINDOW_UNITS = 2.0     # 候选沿线位置差上限；< 本试点跨界点最小间距
                             # 4.25 单位之半（2.125），防邻点串配；负例错位
                             # 5 单位 > 窗口，故能检出
POS_PASS_UNITS = 0.25        # 2px：两侧簇中心各 +-1px 量化（PX=8，1px=0.125）
POS_UNKNOWN_UNITS = 2.0      # 与候选窗口同界，超界即 fail
DIR_PASS_DEG = 6.0           # 支路路径 >=20px、端点抖动 ~1px 时单侧角噪声
                             # <=atan(1/20)=2.9 度，两侧差 <=~5.7 度；实测
                             # 线束连接方向差 0.4/0.9 度（旧阈值 20 度过宽，收紧）
DIR_FAIL_DEG = 45.0          # 0 度（同向）与 90 度（垂直）几何中点：超此更接近
                             # 垂直而非接续；6-45 度可能是 seam 处弯折，判 unknown
INK_MIN_PX = 20              # 49x49 邻域内一根线穿过约 >=35px；实测最小 49px，
                             # 20 低于真线量、高于孤立噪点
TOLERANCE_CALIBRATION = {
    "match_window_units": {"value": MATCH_WINDOW_UNITS,
        "basis": "小于跨界点最小间距 4.25 单位之半，防邻点串配；"
                 "负例错位 5 单位大于窗口可检出"},
    "position_pass_units": {"value": POS_PASS_UNITS,
        "basis": "2px，两侧簇中心各 +-1px 量化（1px=0.125 单位）；"
                 "实测连接位置差全为 0（同 seam 同像素，不作独立标定样本）"},
    "direction_pass_deg": {"value": DIR_PASS_DEG,
        "basis": "支路路径>=20px、端点抖动~1px，单侧角噪声<=2.9 度、"
                 "两侧差<=~5.7 度；实测线束方向差 0.4/0.9 度；旧值 20 度过宽收紧"},
    "direction_fail_deg": {"value": DIR_FAIL_DEG,
        "basis": "同向 0 度与垂直 90 度几何中点；实测 fail 簇 >=89 度，"
                 "pass 簇 <=0.9 度，阈值在间隔内任意取值结论不变"},
    "ink_min_px": {"value": INK_MIN_PX,
        "basis": "49x49 邻域真线穿过约>=35px，实测最小 49px"},
}

def load_ink(code):
    from PIL import Image
    t = TILES[code]
    im = np.asarray(Image.open(ROOT / f"qa/tiles/{t}/{t}_full_8px.png").convert("RGBA")).astype(int)
    gray = im[:, :, :3].mean(axis=2)
    return (im[:, :, 3] > 0) & (gray < 160)

def to_drawing(code, col, row):
    x0, y0, x1, y1 = BBOX[code]
    return (x0 + col / PX, y1 - row / PX)

INK, SKEL, PARAMS, LABELS, COMP = {}, {}, {}, {}, {}

def init_data():
    """加载冻结图块像素并建骨架/连通域（仅 main 调用；导入模块不读数据）。"""
    from skimage.morphology import skeletonize
    from scipy import ndimage
    for c in TILES:
        INK[c] = load_ink(c)
        SKEL[c] = skeletonize(INK[c])
        PARAMS[c] = json.loads(
            (ROOT / f"qa/tiles/{TILES[c]}/params.json").read_text(encoding="utf-8"))
        lab, n = ndimage.label(INK[c], structure=np.ones((3, 3), int))
        LABELS[c] = lab
        objs = ndimage.find_objects(lab)
        COMP[c] = {i + 1: (int((lab[objs[i]] == i + 1).sum()),
                           objs[i][1].stop - objs[i][1].start,
                           objs[i][0].stop - objs[i][0].start)
                   for i in range(n) if objs[i] is not None}

def _run_len(line, idx):
    n=0; i=idx
    while i < len(line) and line[i]: n+=1; i+=1
    i=idx-1
    while i >= 0 and line[i]: n+=1; i-=1
    return n

def classify_crossing(code, x, y, tangent_deg=None, ink=None, labels=None, comp=None):
    """跨界点分类（纯像素，坐标统一图纸单位 PX=8）：
    text_stroke 小连通域；axis_aligned_straight 切线近水平/竖直且直行程长
    （表格线与轴向线束不可分，不冒充线束确认）；wire_candidate 其余（多为斜线）。

    连通域绑定（2026-12-16 GPT 第二轮 P1-2）：只认包含跨界骨架种子的
    墨迹连通域——取离种子最近的墨迹点所属连通域，绝不按面积选最大域
    （邻近表格线/文字的大域不能冒充当前跨界点）。两个连通域离种子
    近乎等距（差 <=1px）无法唯一绑定时判 unknown，不猜。"""
    x0, y0, x1, y1 = BBOX[code]
    col, row = int(round((x - x0) * PX)), int(round((y1 - y) * PX))
    lab = LABELS[code] if labels is None else labels; H, W = lab.shape
    ink = INK[code] if ink is None else ink
    r0, r1 = max(0, row - 16), min(H, row + 17)
    c0, c1 = max(0, col - 16), min(W, col + 17)
    sub_lab = lab[r0:r1, c0:c1]
    ys, xs = np.where(sub_lab > 0)
    if len(xs) == 0:
        return {"class": "unknown", "reason": "邻域无墨迹连通域",
                "binding": "no_ink"}
    # 每连通域离种子的最近墨迹距离（种子=跨界骨架点 col,row）
    dist2 = (xs + c0 - col) ** 2 + (ys + r0 - row) ** 2
    best = {}
    for k in range(len(xs)):
        cid_k = int(sub_lab[ys[k], xs[k]])
        if cid_k not in best or dist2[k] < best[cid_k][0]:
            best[cid_k] = (int(dist2[k]), int(xs[k] + c0), int(ys[k] + r0))
    ranked = sorted(best.items(), key=lambda kv: kv[1][0])
    cid, (d2, ncol, nrow) = ranked[0]
    seed_dist = math.sqrt(d2)
    if len(ranked) > 1 and math.sqrt(ranked[1][1][0]) <= seed_dist + 1.0:
        return {"class": "unknown", "binding": "ambiguous",
                "reason": "两个墨迹连通域离跨界种子近乎等距，无法唯一绑定",
                "seed_dist_px": round(seed_dist, 1),
                "rival_dist_px": round(math.sqrt(ranked[1][1][0]), 1)}
    comp = COMP[code] if comp is None else comp
    area, w, h = comp[cid]
    # 直行程在绑定连通域的最近墨迹点上量（种子可能不在墨迹上）
    run_h = _run_len(ink[nrow], ncol)
    run_v = _run_len(ink[:, ncol], nrow)
    if w <= 128 and h <= 128:
        cls = "text_stroke"
    elif tangent_deg is not None and (min(tangent_deg % 180, 180 - tangent_deg % 180) <= 6
                                      or abs(tangent_deg % 180 - 90) <= 6) \
            and max(run_h, run_v) >= 160:
        cls = "axis_aligned_straight"
    elif max(w, h) >= 320 and min(w, h) <= 32:
        cls = "axis_aligned_straight"
    else:
        cls = "wire_candidate"
    return {"class": cls, "binding": "seed_component", "comp_id": cid,
            "seed_dist_px": round(seed_dist, 1),
            "comp_area_px": area, "comp_w_px": w, "comp_h_px": h,
            "run_h_px": run_h, "run_v_px": run_v}

# ---------- 重叠区像素一致性（坐标对齐证据） ----------
def overlap_identity(c1, c2):
    """两块重叠区墨迹是否逐像素一致。"""
    a, b = BBOX[c1], BBOX[c2]
    ox0, oy0 = max(a[0], b[0]), max(a[1], b[1])
    ox1, oy1 = min(a[2], b[2]), min(a[3], b[3])
    def crop(code):
        x0, y0, x1, y1 = BBOX[code]
        c0, c1_ = int((ox0 - x0) * PX), int((ox1 - x0) * PX)
        r0, r1 = int((y1 - oy1) * PX), int((y1 - oy0) * PX)
        return INK[code][r0:r1, c0:c1_]
    i1, i2 = crop(c1), crop(c2)
    return {"overlap_bbox": [ox0, oy0, ox1, oy1], "shape": list(i1.shape),
            "diff_px": int((i1 != i2).sum()), "ink_px": int(i1.sum())}

# ---------- 跨界点提取 ----------
def clusters_1d(idxs, gap=24):
    """一维下标聚类，返回 [(center, lo, hi)]。"""
    if len(idxs) == 0:
        return []
    groups, cur = [], [idxs[0]]
    for i in idxs[1:]:
        if i - cur[-1] <= gap:
            cur.append(i)
        else:
            groups.append(cur); cur = [i]
    groups.append(cur)
    return [(float(np.mean(g)), int(g[0]), int(g[-1])) for g in groups]


def mask_side_pixels(sub, axis, side, boundary_idx):
    """只保留边界一侧的原始像素，另一侧清零（边界线本身保留）。

    axis='x'：side='neg' 保留列 <= boundary_idx，'pos' 保留列 >= boundary_idx。
    axis='y'：图纸 y 正侧 = 图像行负侧，side='pos' 保留行 <= boundary_idx，
              'neg' 保留行 >= boundary_idx。
    绝不复制/镜像另一侧像素（2026-12-16 GPT P1-1：旧代码
    sub[:, bc+1:] = sub[:, :bc] 把负侧像素复制到正侧）。"""
    out = np.array(sub, copy=True)
    if side is None:
        return out
    if axis == "x":
        if side == "neg":
            out[:, boundary_idx + 1:] = False
        elif side == "pos":
            out[:, :boundary_idx] = False
        else:
            raise ValueError(f"side 须为 neg/pos/None，收到 {side!r}")
    elif axis == "y":
        if side == "pos":
            out[boundary_idx + 1:, :] = False
        elif side == "neg":
            out[:boundary_idx, :] = False
        else:
            raise ValueError(f"side 须为 neg/pos/None，收到 {side!r}")
    else:
        raise ValueError(f"axis 须为 x/y，收到 {axis!r}")
    return out

def tangent_deg_from_mask(sub, c0=0, r0=0):
    """骨架像素掩膜的切线角（图纸坐标，0-180 度）；像素 <8 返回 None。
    仅供夹具对照；跨界切线一律用 branch_tangent 沿支路追踪（见下）。"""
    ys, xs = np.where(sub)
    if len(xs) < 8:
        return None
    pts = np.column_stack([xs + c0, ys + r0]).astype(float)
    pts -= pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    return math.degrees(math.atan2(-vt[0][1], vt[0][0])) % 180

def branch_tangent(sub, seed_rc, into_rc, seed_cluster_rc=(), max_steps=80):
    """沿当前跨界点在本侧的骨架支路追踪有序路径并拟合切线。

    2026-12-16 GPT 第二轮 P1-1：旧法对 96x96 窗口内全部骨架像素做
    PCA，邻近表格线/文字/更长的邻线会主导主成分。改法：从跨界种子
    出发，只沿与种子连通的支路走；每步在未访邻居中按与当前走向的
    夹角选延续方向。交叉处直行延续唯一最优时继续；两条延续近乎
    等优（夹角差 <15 度）或无合理延续时判 ambiguous，不猜方向。
    与种子不连通的邻线无论多长都不进入路径。

    sub: 本侧掩膜后的骨架窗口；seed_rc: 种子 (row, col)（窗口坐标）；
    into_rc: 指向本侧内部的单位向量 (drow, dcol)；
    seed_cluster_rc: 同一跨界簇在边界线上的骨架点（预访，避免串股）。
    返回 (deg|None, status, path_px)。"""
    H, W = sub.shape
    sr, sc = int(round(seed_rc[0])), int(round(seed_rc[1]))
    if not (0 <= sr < H and 0 <= sc < W) or not sub[sr, sc]:
        # 种子落在簇中心可能无骨架像素：找 3px 内最近骨架点
        cand = [(abs(r - sr) + abs(c - sc), r, c)
                for r in range(max(0, sr - 3), min(H, sr + 4))
                for c in range(max(0, sc - 3), min(W, sc + 4)) if sub[r, c]]
        if not cand:
            return None, "no_seed_skeleton", 0
        _, sr, sc = min(cand)
    visited = {(int(r), int(c)) for r, c in seed_cluster_rc}
    visited.add((sr, sc))
    path = [(sr, sc)]
    heading = None
    branch_after = False
    cur = (sr, sc)
    for _ in range(max_steps):
        nbrs = [(cur[0] + dr, cur[1] + dc)
                for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                if (dr or dc) and 0 <= cur[0] + dr < H and 0 <= cur[1] + dc < W
                and sub[cur[0] + dr, cur[1] + dc]
                and (cur[0] + dr, cur[1] + dc) not in visited]
        if not nbrs:
            break
        steps = []
        for r, c in nbrs:
            dr, dc = r - cur[0], c - cur[1]
            n = math.hypot(dr, dc)
            steps.append(((r, c), dr / n, dc / n))
        if heading is None:
            # 首步：选最深入本侧的邻居；等深且方向不同 = 无法唯一选支路
            scored = sorted(steps, key=lambda s: -(s[1] * into_rc[0] + s[2] * into_rc[1]))
            top = scored[0][1] * into_rc[0] + scored[0][2] * into_rc[1]
            rivals = [s for s in scored[1:]
                      if s[1] * into_rc[0] + s[2] * into_rc[1] >= top - 0.1
                      and abs(s[1] * scored[0][2] - s[2] * scored[0][1]) > 0.5]
            if rivals:
                return None, "ambiguous_branch", len(path)
            nxt = scored[0]
        else:
            def ang(s):
                cosv = max(-1.0, min(1.0, s[1] * heading[0] + s[2] * heading[1]))
                return math.degrees(math.acos(cosv))
            scored = sorted(steps, key=ang)
            if ang(scored[0]) > 75 or (len(scored) > 1 and ang(scored[1]) <= 60
                    and ang(scored[1]) - ang(scored[0]) < 15):
                # 已追踪 >=20px 有序路径后才遇分叉：局部切线已由该段
                # 路径确定，记录 ok_branch_after；更早遇分叉判 unknown
                if len(path) >= 20:
                    branch_after = True
                    break
                return None, "ambiguous_branch", len(path)
            nxt = scored[0]
        step = (nxt[1], nxt[2])
        if heading is None:
            heading = step
        else:
            hr = 0.7 * heading[0] + 0.3 * step[0]
            hc = 0.7 * heading[1] + 0.3 * step[1]
            n = math.hypot(hr, hc)
            heading = (hr / n, hc / n)
        cur = nxt[0]
        visited.add(cur)
        path.append(cur)
    if len(path) < 8:
        return None, "insufficient_path", len(path)
    pts = np.array([(c, r) for r, c in path], float)
    pts -= pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    deg = math.degrees(math.atan2(-vt[0][1], vt[0][0])) % 180
    return deg, ("ok_branch_after" if branch_after else "ok"), len(path)

def line_crossings(code, axis, value, lo, hi, side=None, skel=None, ink=None):
    """块骨架在共同边界线上的跨界点。axis='x' 竖线 x=value, y in [lo,hi]；
    axis='y' 横线 y=value, x in [lo,hi]。两块独立提取同一条线。"""
    sk = SKEL[code] if skel is None else skel
    x0, y0, x1, y1 = BBOX[code]
    H, W = sk.shape
    labels = comp = None
    if ink is not None:
        from scipy import ndimage as _ndi
        labels, _n = _ndi.label(ink, structure=np.ones((3, 3), int))
        _objs = _ndi.find_objects(labels)
        comp = {i + 1: (int((labels[_objs[i]] == i + 1).sum()),
                        _objs[i][1].stop - _objs[i][1].start,
                        _objs[i][0].stop - _objs[i][0].start)
                for i in range(_n) if _objs[i] is not None}
    if axis == "x":
        col = int(round((value - x0) * PX))
        r_lo, r_hi = int((y1 - hi) * PX), int((y1 - lo) * PX)
        idx = np.where(sk[r_lo:r_hi, col])[0] + r_lo
    else:
        row = int(round((y1 - value) * PX))
        c_lo, c_hi = int((lo - x0) * PX), int((hi - x0) * PX)
        idx = np.where(sk[row, c_lo:c_hi])[0] + c_lo
    out = []
    for pi, (center, clo, chi) in enumerate(clusters_1d(idx)):
        col, row = (int(round((value - x0) * PX)), center) if axis == "x" else \
                   (center, int(round((y1 - value) * PX)))
        r0, r1 = int(max(0, row - 48)), int(min(H, row + 49))
        c0, c1 = int(max(0, col - 48)), int(min(W, col + 49))
        sub = sk[r0:r1, c0:c1]
        # 非共享证据：切线只用本块一侧原始像素（side=neg/pos 为沿轴负/正侧）
        if side and axis == "x":
            sub = mask_side_pixels(sub, axis, side,
                                   int(round((value - x0) * PX)) - c0)
        elif side and axis == "y":
            sub = mask_side_pixels(sub, axis, side,
                                   int(round((y1 - value) * PX)) - r0)
        # 切线：从跨界种子沿本侧支路追踪（P1-1），不用窗口全像素 PCA
        if axis == "x":
            into = (0.0, -1.0) if side == "neg" else (0.0, 1.0)
            cluster_rc = [(int(i) - r0, int(round(col)) - c0)
                          for i in idx if clo <= i <= chi]
        else:
            into = (-1.0, 0.0) if side == "pos" else (1.0, 0.0)
            cluster_rc = [(int(round(row)) - r0, int(i) - c0)
                          for i in idx if clo <= i <= chi]
        seed_idx = min((i for i in idx if clo <= i <= chi),
                       key=lambda i: abs(i - center))
        seed_col, seed_row = (col, seed_idx) if axis == "x" else (seed_idx, row)
        ang, tstatus, path_px = branch_tangent(
            sub, (seed_row - r0, seed_col - c0), into,
            seed_cluster_rc=cluster_rc)
        dx, dy = to_drawing(code, col, row)
        sx, sy = to_drawing(code, seed_col, seed_row)
        rec = {"tile": code, "port_id": f"{code}:{axis}{value}:{pi}",
               "x": round(dx, 3), "y": round(dy, 3),
               "tangent_deg": None if ang is None else round(ang, 1),
               "tangent_status": tstatus, "tangent_path_px": path_px,
               "span_px": chi - clo + 1,
               "classification": classify_crossing(code, sx, sy, None if ang is None else round(ang,1), ink=ink, labels=labels, comp=comp)}
        rec["evidence_sha256"] = hashlib.sha256(
            json.dumps(rec, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        out.append(rec)
    return out

def in_table(code, x, y):
    bx0, by0, bx1, by1 = BBOX[code]
    col, row = (x - bx0) * PX, (by1 - y) * PX
    for r in PARAMS[code].get("tables_masked") or []:
        if len(r) == 4 and r[0] <= col <= r[2] and r[1] <= row <= r[3]:
            return True
    return False

# ---------- 边界匹配：重叠带骨架连通 ----------
SIDES = {("A", "B"): ("neg", "pos"), ("A", "C"): ("pos", "neg"),
         ("B", "D"): ("pos", "neg"), ("C", "D"): ("neg", "pos")}

def match_pts(from_pts, to_pts, axis):
    """二部图全局一对一匹配（2026-12-16 GPT 第二轮 P1-3）。

    旧法逐点贪心：有两个候选的点先被标 contention，会阻断另一个
    只有一个候选的点，即使存在唯一全局匹配。改法：候选边
    （沿线位置差 <=2 单位）构成二部图，按连通分量枚举全部最大
    匹配——唯一最大匹配才接受为连接；多解分量整体报 contention
    （含候选边与解数），不接受其中任何一对；在所有最大匹配中都
    未匹配的点报 missing/unexpected。结果与输入顺序无关。"""
    pos = (lambda p: p["y"]) if axis == "x" else (lambda p: p["x"])
    adj = {i: [j for j, tp in enumerate(to_pts)
               if abs(pos(tp) - pos(fp)) <= MATCH_WINDOW_UNITS]
           for i, fp in enumerate(from_pts)}
    radj = {j: [i for i in adj if j in adj[i]] for j in range(len(to_pts))}
    conns, contention, missing, unexpected = [], [], [], []
    seen_f, seen_t = set(), set()
    for i0 in range(len(from_pts)):
        if i0 in seen_f:
            continue
        if not adj[i0]:
            seen_f.add(i0); missing.append(from_pts[i0]); continue
        # 收集二部连通分量
        comp_f, comp_t, stack = [], [], [("f", i0)]
        seen_f.add(i0)
        while stack:
            kind, k = stack.pop()
            if kind == "f":
                comp_f.append(k)
                for j in adj[k]:
                    if j not in seen_t:
                        seen_t.add(j); stack.append(("t", j))
            else:
                comp_t.append(k)
                for i in radj[k]:
                    if i not in seen_f:
                        seen_f.add(i); stack.append(("f", i))
        # 枚举该分量全部最大匹配（分量小；按 from 顺序回溯）
        order = sorted(comp_f, key=lambda i: len(adj[i]))
        solutions, best = [], [-1]
        def rec(k, used_t, chosen):
            if k == len(order):
                if len(chosen) > best[0]:
                    best[0] = len(chosen); solutions.clear()
                    solutions.append(list(chosen))
                elif len(chosen) == best[0]:
                    solutions.append(list(chosen))
                return
            # 剪枝：即使剩余全匹配也达不到当前最优
            if len(chosen) + (len(order) - k) < best[0]:
                return
            i = order[k]
            for j in adj[i]:
                if j not in used_t:
                    used_t.add(j); chosen.append((i, j))
                    rec(k + 1, used_t, chosen)
                    chosen.pop(); used_t.discard(j)
            rec(k + 1, used_t, chosen)  # i 不匹配
        rec(0, set(), [])
        matched_f = [set(i for i, _ in s) for s in solutions]
        matched_t = [set(j for _, j in s) for s in solutions]
        for i in comp_f:
            if all(i not in mf for mf in matched_f):
                missing.append(from_pts[i])
        for j in comp_t:
            if all(j not in mt for mt in matched_t):
                unexpected.append(to_pts[j])
        if len(solutions) == 1:
            for i, j in sorted(solutions[0]):
                conns.append((from_pts[i], to_pts[j]))
        else:
            amb_f = [i for i in comp_f if any(i in mf for mf in matched_f)]
            amb_t = [j for j in comp_t if any(j in mt for mt in matched_t)]
            contention.append({
                "from": [from_pts[i] for i in amb_f],
                "to": [to_pts[j] for j in amb_t],
                "candidate_edges": [[from_pts[i], to_pts[j]]
                                    for i in amb_f for j in adj[i]],
                "solutions_n": len(solutions)})
    for j, tp in enumerate(to_pts):
        if j not in seen_t:
            unexpected.append(tp)
    return conns, contention, missing, unexpected

def match_boundary(c_from, c_to, axis, value, lo, hi):
    """共同边界线上两块独立跨界点匹配（切线用各自一侧像素，非共享证据）：
    沿线位置差<=2单位候选，恰一候选连接，多候选争用，无候选 missing/unexpected。"""
    sf, st = SIDES[(c_from, c_to)]
    from_pts = line_crossings(c_from, axis, value, lo, hi, side=sf)
    to_pts = line_crossings(c_to, axis, value, lo, hi, side=st)
    conns, contention, missing, unexpected = match_pts(from_pts, to_pts, axis)
    return {"from": c_from, "to": c_to, "axis": axis, "value": value,
            "from_crossings": from_pts, "to_crossings": to_pts,
            "connections": conns, "missing": missing,
            "unexpected": unexpected, "contention": contention}

def check_connection(fp, tp, boundary=None):
    """边界检查 7 项。"""
    dist = math.hypot(fp["x"] - tp["x"], fp["y"] - tp["y"])
    # 位置：两跨界点在重叠带两端，间距应≈重叠宽60（斜线更长）；查横向偏移
    checks = {}
    checks["1_position"] = {"dist_units": round(dist, 2),
                            "verdict": "pass" if dist <= POS_PASS_UNITS else ("unknown" if dist <= POS_UNKNOWN_UNITS else "fail")}
    if fp["tangent_deg"] is None or tp["tangent_deg"] is None:
        checks["2_direction"] = {"verdict": "unknown", "reason": "切线量测缺失"}
    else:
        d = abs(fp["tangent_deg"] - tp["tangent_deg"]) % 180
        d = min(d, 180 - d)
        checks["2_direction"] = {"diff_deg": round(d, 1),
                                 "verdict": "pass" if d <= DIR_PASS_DEG else ("unknown" if d <= DIR_FAIL_DEG else "fail")}
    # 3 墨迹连续：两块各自邻域墨迹量 + 骨架跨界 span 实测
    def ink_disc(pt):
        x0, y0, x1, y1 = BBOX[pt["tile"]]
        col, row = int(round((pt["x"] - x0) * PX)), int(round((y1 - pt["y"]) * PX))
        sub = INK[pt["tile"]][max(0, row - 24):row + 25, max(0, col - 24):col + 25]
        return int(sub.sum())
    ink_f, ink_t = ink_disc(fp), ink_disc(tp)
    checks["3_ink_continuity"] = {
        "ink_px_from": ink_f, "ink_px_to": ink_t,
        "span_px_from": fp["span_px"], "span_px_to": tp["span_px"],
        "verdict": "pass" if ink_f >= INK_MIN_PX and ink_t >= INK_MIN_PX else "fail"}
    checks["4_line_number"] = {"verdict": "unknown", "reason": "几何层不判线号，待第三层",
                               "layer": "deferred_layer3"}
    if boundary is None:
        checks["5_uniqueness"] = {"verdict": "unknown", "reason": "无边界上下文"}
        checks["6_completeness"] = {"verdict": "unknown", "reason": "无边界上下文"}
    else:
        checks["5_uniqueness"] = {
            "contention_n": len(boundary["contention"]),
            "verdict": "pass" if not boundary["contention"] else "fail"}
        checks["6_completeness"] = {
            "missing_n": len(boundary["missing"]),
            "unexpected_n": len(boundary["unexpected"]),
            "verdict": "pass" if not boundary["missing"] and not boundary["unexpected"] else "fail"}
    tbl_f = in_table(fp["tile"], fp["x"], fp["y"])
    tbl_t = in_table(tp["tile"], tp["x"], tp["y"])
    cls_f = fp["classification"]["class"]; cls_t = tp["classification"]["class"]
    wire = cls_f == "wire_candidate" and cls_t == "wire_candidate"
    checks["7_table_symbol"] = {
        "in_table_mask": tbl_f or tbl_t,
        "in_table_from": tbl_f, "in_table_to": tbl_t,
        "class_from": cls_f, "class_to": cls_t,
        "is_wire_connection": wire,
        "verdict": "pass" if wire else "unknown",
        "reason": None if wire else "跨界点分类非线束候选，不计入线束连接"}
    verdicts = [v["verdict"] for v in checks.values()]
    overall = "fail" if "fail" in verdicts else ("unknown" if "unknown" in verdicts else "pass")
    # 几何总评只计几何检查 1/2/3/5/6；线号（4）deferred、分类三态（7）
    # 单独裁定，不混入几何 pass/fail（2026-12-17 三态判据）
    geom = [checks[k]["verdict"] for k in
            ("1_position", "2_direction", "3_ink_continuity",
             "5_uniqueness", "6_completeness")]
    geom_overall = "fail" if "fail" in geom else ("unknown" if "unknown" in geom else "pass")
    state, state_reason = connection_state(cls_f, cls_t, tbl_f, tbl_t, geom_overall)
    return {"from_pt": fp, "to_pt": tp, "checks": checks, "overall": overall,
            "geometry_overall": geom_overall,
            "state": state, "state_reason": state_reason}

def connection_state(cls_f, cls_t, in_table_from, in_table_to, geometry_overall):
    """连接三态（2026-12-17 GPT 锁定判据裁定）：
    - confirmed_wire：两侧均 wire_candidate 且几何检查全 pass
      （几何层确认；语义/线号层仍 deferred，故块锁定至多
      geometry_provisional，不冒充正式语义锁定）；
    - confirmed_non_wire：两侧均有正面非线束证据（均落在表格掩膜内、
      分类非线束）且几何非 fail——只有此类才不阻断正式锁定。
      几何 unknown 不挡（表格内文字笔画切线常缺失，方向检查对
      非线束不适用；Gimi 双查提醒），几何 fail 挡（证据自相矛盾）；
    - undetermined：其余一切。axis_aligned_straight 是表格线与轴向
      线束不可分、text_stroke 可能是短线束段、分类不一致/unknown、
      几何 unknown/fail，都没有正面证据确认非线束，判无法判断，
      阻断正式锁定（旧判据把非线束 fail 直接放行，作废）。"""
    if cls_f == "wire_candidate" and cls_t == "wire_candidate":
        if geometry_overall == "pass":
            return "confirmed_wire", "两侧 wire_candidate 且几何全 pass"
        return "undetermined", f"两侧 wire_candidate 但几何 {geometry_overall}"
    if in_table_from and in_table_to and geometry_overall != "fail" \
            and cls_f != "wire_candidate" and cls_t != "wire_candidate" \
            and cls_f != "unknown" and cls_t != "unknown":
        return "confirmed_non_wire", "两侧均在表格掩膜内、分类非线束且几何非 fail"
    if cls_f != cls_t:
        reason = f"两侧分类不一致（{cls_f}/{cls_t}），无正面证据确认"
    elif cls_f == "axis_aligned_straight":
        reason = "轴向直行：表格线与轴向线束不可分，无正面非线束证据"
    elif cls_f == "text_stroke":
        reason = "小连通域：文字笔画与短线束段不可分，无正面非线束证据"
    else:
        reason = f"分类 {cls_f} 无正面确认证据"
    if geometry_overall != "pass":
        reason += f"；几何 {geometry_overall}"
    return "undetermined", reason

# 四条内边界
BOUNDS = [("A", "B", "x", 25920, 850, 1150), ("A", "C", "y", 902, 25550, 25950),
          ("B", "D", "y", 902, 25890, 26290), ("C", "D", "x", 25920, 654, 954)]
results = {}

# ---------- 顺序拼接控制层 ----------
def run_order(order, results_map=None):
    """order 如 ['A','B','C','D']。三态锁定判据（2026-12-17 GPT 裁定）：
    - 硬阻断 blocked：missing/unexpected/contention，或两侧
      wire_candidate 连接几何非 pass（真线束接续没证实）；
    - 正式锁定 formal：与已确认区每条边界的连接全部 confirmed_wire
      或 confirmed_non_wire（无法判断为 0）；
    - geometry_provisional：无硬阻断但存在 undetermined 连接——
      无法判断阻断正式锁定，只给几何层临时锁定；确认非线束才不阻断。
      起点块无边界证据，同样只给 geometry_provisional。
    返回锁定记录（含 lock_status 与三态计数）与确认线束连接集合。"""
    confirmed, locked, blocked, conn_set = [], [], [], set()
    edge_map = {("A", "B"): "A-B", ("A", "C"): "A-C", ("B", "D"): "B-D", ("C", "D"): "C-D"}
    for code in order:
        if not confirmed:
            confirmed.append(code)
            locked.append({"tile": code, "via": "起点", "version": 1,
                           "lock_status": "geometry_provisional",
                           "lock_reason": "起点块无边界证据，不给正式锁定"})
            continue
        neigh = [c for c in confirmed if tuple(sorted((c, code))) in
                 [tuple(sorted(k)) for k in edge_map]]
        amb, state_counts = [], {}
        for nb in neigh:
            key = edge_map[tuple(sorted((nb, code)))]
            m = (results if results_map is None else results_map)[key]
            counts = {"confirmed_wire": 0, "confirmed_non_wire": 0,
                      "undetermined": 0}
            for c in m["checked"]:
                counts[c["state"]] += 1
            state_counts[key] = counts
            n_hard = len(m["missing"]) + len(m["unexpected"]) + len(m["contention"]) + \
                sum(1 for c in m["checked"]
                    if c["checks"]["7_table_symbol"]["is_wire_connection"]
                    and c["geometry_overall"] != "pass")
            if n_hard:
                amb.append({"boundary": key, "ambiguity_count": n_hard,
                            "state_counts": counts})
        if amb:
            blocked.append({"tile": code, "reason": amb})
        else:
            undet = sum(v["undetermined"] for v in state_counts.values())
            status = "formal" if undet == 0 else "geometry_provisional"
            confirmed.append(code)
            locked.append({"tile": code, "via": neigh,
                           "version": len(locked) + 1,
                           "lock_status": status,
                           "lock_reason": "连接全部确认（线束/非线束）" if undet == 0
                           else f"存在 {undet} 条 undetermined 连接，"
                                "阻断正式锁定，只给 geometry_provisional",
                           "state_counts": state_counts})
            for nb in neigh:
                key = edge_map[tuple(sorted((nb, code)))]
                for c in (results if results_map is None else results_map)[key]["checked"]:
                    if c["state"] == "confirmed_wire":
                        conn_set.add((key, round(c["from_pt"]["x"], 1), round(c["from_pt"]["y"], 1)))
    return {"order": order, "locked": locked, "blocked": blocked,
            "connection_set": sorted(conn_set)}

# ---------- 负例：扰动真实像素后重提取必须检出 ----------
def _shift_ink(ink, axis, units=5.0):
    """像素级错位：墨迹整体沿边界方向移 units 图纸单位，卷绕带清零。"""
    px = int(round(units * PX)); out = np.zeros_like(ink)
    if axis == "x":      # 图纸 y+units = 图像行上移
        out[:-px, :] = ink[px:, :]
    else:                # 图纸 x+units = 图像列右移
        out[:, px:] = ink[:, :-px]
    return out

def pixel_negative_control(bound):
    """对侧真实像素错位/擦除 -> 重新骨架化 -> 独立提取 -> 匹配。
    不扰动坐标清单（2026-12-16 GPT 第一轮 P1-3）。

    擦除目标（第二轮 P1-4）：必须是两侧分类均为 wire_candidate 的
    真实线束候选连接的对侧跨界点，不再擦 base_to[0] 冒充。记录
    目标点原图证据（坐标/分类/切线/证据哈希）、预期与实际状态。
    本边界无此类连接时如实报 not_applicable，不构造假负例；
    断线/邻线诱导/表格线假接续的成套正负例在回归测试中以合成
    像素夹具覆盖（人工确认真值不由算法自证，见报告说明）。"""
    from skimage.morphology import skeletonize
    cf, ct, axis, value, lo, hi = bound
    sf, st = SIDES[(cf, ct)]
    from_pts = line_crossings(cf, axis, value, lo, hi, side=sf)
    base_to = line_crossings(ct, axis, value, lo, hi, side=st)
    base_conns, _, _, _ = match_pts(from_pts, base_to, axis)
    wire_pairs = [(f, t) for f, t in base_conns
                  if f["classification"]["class"] == "wire_candidate"
                  and t["classification"]["class"] == "wire_candidate"]
    shifted_ink = _shift_ink(INK[ct], axis, 5.0)
    shifted_pts = line_crossings(ct, axis, value, lo, hi, side=st,
                                 skel=skeletonize(shifted_ink), ink=shifted_ink)
    c1 = match_pts(from_pts, shifted_pts, axis)
    out = {
        "pixel_shift_5units": {"connections": len(c1[0]), "missing": len(c1[2]),
                               "unexpected": len(c1[3]),
                               "to_crossings_n": len(shifted_pts),
                               "detected": len(c1[2]) + len(c1[3]) > 0}}
    if not wire_pairs:
        out["pixel_erase_wire"] = {
            "status": "not_applicable",
            "reason": "本边界无两侧均为 wire_candidate 的连接，"
                      "无真实线束候选点可擦，不以普通跨界点冒充",
            "detected": None}
        return out
    target_from, target_to = wire_pairs[0]
    erased_ink = INK[ct].copy()
    x0, y0, x1, y1 = BBOX[ct]
    col = int(round((target_to["x"] - x0) * PX))
    row = int(round((y1 - target_to["y"]) * PX))
    erased_ink[max(0, row - 48):row + 49, max(0, col - 48):col + 49] = False
    erased_pts = line_crossings(ct, axis, value, lo, hi, side=st,
                                skel=skeletonize(erased_ink), ink=erased_ink)
    c2 = match_pts(from_pts, erased_pts, axis)
    pos = (lambda p: p["y"]) if axis == "x" else (lambda p: p["x"])
    target_missing = any(abs(pos(p) - pos(target_from)) <= 0.01 for p in c2[2])
    out["pixel_erase_wire"] = {
        "status": "done",
        "target_from_port": target_from["port_id"],
        "target_to_port": target_to["port_id"],
        "target_to_xy": [target_to["x"], target_to["y"]],
        "target_class_from": target_from["classification"]["class"],
        "target_class_to": target_to["classification"]["class"],
        "target_tangent_from": target_from["tangent_deg"],
        "target_tangent_to": target_to["tangent_deg"],
        "target_evidence_sha256": target_to["evidence_sha256"],
        "expected": "擦除后该线束连接消失、from 点报 missing、边界不得锁定",
        "connections": len(c2[0]), "missing": len(c2[2]),
        "unexpected": len(c2[3]), "to_crossings_n": len(erased_pts),
        "target_reported_missing": target_missing,
        "detected": target_missing}
    return out

def negative_controls():
    return {f"{b[0]}-{b[1]}": pixel_negative_control(b) for b in BOUNDS}

# ---------- 切割前冻结规则 manifest（GPT 第二轮 §四） ----------
def build_manifest(results_map, overlap):
    """版本化冻结 manifest：全局原点/仿射、固定网格、core ownership、
    seam 全局坐标、渲染参数、重叠一致性门禁、真实邻接表、端口证据。
    禁止逐块单独缩放、复制对侧像素；候选全集为两侧独立提取清单，
    不以算法自身清单自证完整（完整性仍待独立候选全集）。"""
    tiles = {}
    for code, t in TILES.items():
        x0, y0, x1, y1 = BBOX[code]
        png = ROOT / f"qa/tiles/{t}/{t}_full_8px.png"
        tiles[code] = {
            "tile_id": t, "bbox_drawing": [x0, y0, x1, y1],
            "core_ownership_drawing": [
                x0 if code in "AC" else 25920,
                902 if code in "AB" else y0,
                25920 if code in "AC" else x1,
                y1 if code in "AB" else 902],
            "overlap_role": "context_only",
            "affine_px_to_drawing": {"x": f"{x0} + col/{PX}",
                                     "y": f"{y1} - row/{PX}"},
            "render": {"px_per_unit": PX, "rotation_deg": 0,
                       "crop_offset_px": [0, 0],
                       "size_px": [int((x1 - x0) * PX), int((y1 - y0) * PX)]},
            "input_png_sha256": hashlib.sha256(png.read_bytes()).hexdigest()
            if png.exists() else None}
    return {
        "manifest_version": "tilewise-pilot-20261216-r3-tristate",
        "global_origin_drawing": [25550, 654],
        "grid": {"tile_units": [400, 300], "overlap_units": 60,
                 "step_units": [340, 240], "seam": "overlap_midline"},
        "tiles": tiles,
        "adjacency": [{"boundary": f"{a}-{b}", "axis": ax, "seam_value": v,
                       "range": [lo, hi]} for a, b, ax, v, lo, hi in BOUNDS],
        "overlap_consistency_gate": {
            "rule": "重叠区逐像素差记录在案；diff_px>0 须在报告说明，"
                    "不自动判 pass",
            "actual": overlap},
        "ports": {k: {"from": m["from_crossings"], "to": m["to_crossings"]}
                  for k, m in results_map.items()},
        "pre_cut_rules": {
            "frozen_before_cutting": "网格/seam/core ownership/仿射/邻接/"
                "三态判据/锁定判据/容差在切割前冻结（本清单），"
                "逐块拼接只按冻结规则对齐，不逐块改规则迁就结果",
            "connection_states": {
                "confirmed_wire": "两侧 wire_candidate 且几何全 pass（几何层确认）",
                "confirmed_non_wire": "两侧均在表格掩膜内、分类非线束且几何非 fail；"
                    "只有此类不阻断正式锁定",
                "undetermined": "其余一切（轴向不可分/小连通域/分类不一致/"
                    "几何 unknown/fail）；阻断正式锁定"},
            "lock_criteria": {
                "blocked": "missing/unexpected/contention 或线束连接几何非 pass",
                "formal": "与已确认区全部连接均为 confirmed_wire/confirmed_non_wire",
                "geometry_provisional": "无硬阻断但存在 undetermined；"
                    "起点块无边界证据亦为此态。几何层至多 provisional，"
                    "语义/线号层未过不冒充正式锁定"},
            "tolerance_calibration": TOLERANCE_CALIBRATION},
        "candidate_universe_note": "端口清单为两侧独立提取结果；"
        "完整性不由本清单自证，独立候选全集待语义层试点补齐。",
        "forbidden": ["逐块单独缩放", "复制/镜像对侧像素",
                      "用算法自身候选清单自证完整"]}

def slim(m):
    return {"from": m["from"], "to": m["to"],
            "from_crossings_n": len(m["from_crossings"]),
            "to_crossings_n": len(m["to_crossings"]),
            "connections": m["checked"], "missing": m["missing"],
            "unexpected": m["unexpected"], "contention": m["contention"]}


def main():
    """从冻结图块输入重新生成试点结果 JSON + overlay，并打印运行日志。
    命令：PYTHONPATH=~/workspace/.pylibs ~/workspace/.py312/python/bin/python3.12 \
          code/tilewise_stitch_pilot_20261216.py"""
    from PIL import Image, ImageDraw
    init_data()
    OUT.mkdir(parents=True, exist_ok=True)
    results.clear()
    for cf, ct, axis, value, lo, hi in BOUNDS:
        m = match_boundary(cf, ct, axis, value, lo, hi)
        m["checked"] = [check_connection(f, t, boundary=m) for f, t in m["connections"]]
        results[f"{cf}-{ct}"] = m
    NEG = negative_controls()
    order1 = run_order(["A", "B", "C", "D"])
    order2 = run_order(["A", "C", "B", "D"])

    # ---------- 旧管线对照 ----------
    old = {}
    try:
        sr = json.loads((ROOT / "qa/stitch_pilot/stitch_result_65tiles.json").read_text(encoding="utf-8"))
        tiles = sr.get("tiles") or sr
        if isinstance(tiles, dict):
            for code, t in TILES.items():
                rec = tiles.get(t) or {}
                bc = rec.get("boundary_continuation") or {}
                old[code] = len(bc.get("boundary_crossings") or [])
    except Exception as e:
        old = {"error": str(e)}

    # ---------- overlay ----------
    # 组合画布：x 25550-26290, y 654-1150；降采样 2px/单位
    scale = 2.0
    W = int((26290 - 25550) * scale); H = int((1150 - 654) * scale)
    canvas = Image.new("RGB", (W, H), "white")
    for code in TILES:
        t = TILES[code]
        im = Image.open(ROOT / f"qa/tiles/{t}/{t}_full_8px.png").convert("RGB")
        x0, y0, x1, y1 = BBOX[code]
        im = im.resize((int((x1 - x0) * scale), int((y1 - y0) * scale)))
        canvas.paste(im, (int((x0 - 25550) * scale), int((1150 - y1) * scale)))
    dr = ImageDraw.Draw(canvas)
    for code in TILES:  # 块边界橙框
        x0, y0, x1, y1 = BBOX[code]
        dr.rectangle([(x0 - 25550) * scale, (1150 - y1) * scale,
                      (x1 - 25550) * scale, (1150 - y0) * scale], outline="orange", width=2)
        dr.text(((x0 - 25550) * scale + 6, (1150 - y1) * scale + 6), code, fill="orange")
    def mark(x, y, color, r=7):
        cx, cy = (x - 25550) * scale, (1150 - y) * scale
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=3)
    for key, m in results.items():
        for c in m["checked"]:
            col = {"confirmed_wire": "green", "confirmed_non_wire": "gray",
                   "undetermined": "blue"}[c["state"]]
            if c["geometry_overall"] == "fail":
                col = "red"
            mark(c["from_pt"]["x"], c["from_pt"]["y"], col)
            mark(c["to_pt"]["x"], c["to_pt"]["y"], col)
            dr.line([((c["from_pt"]["x"] - 25550) * scale, (1150 - c["from_pt"]["y"]) * scale),
                     ((c["to_pt"]["x"] - 25550) * scale, (1150 - c["to_pt"]["y"]) * scale)],
                    fill=col, width=2)
        for p in m["missing"] + m["unexpected"]:
            mark(p["x"], p["y"], "red", 9)
        for ct in m["contention"]:
            for p in ct["from"] + ct["to"]:
                mark(p["x"], p["y"], "magenta", 9)
    overlay_path = OUT / "tilewise_pilot_overlay_20261216.png"
    canvas.save(overlay_path)

    summary = {
        "overlap_identity": {f"{a}-{b}": overlap_identity(a, b)
                             for a, b in [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")]},
        "boundaries": {k: slim(m) for k, m in results.items()},
        "order1": order1, "order2": order2,
        "orders_consistent": order1["connection_set"] == order2["connection_set"]
            and {l["tile"]: l["lock_status"] for l in order1["locked"]}
            == {l["tile"]: l["lock_status"] for l in order2["locked"]}
            and [b["tile"] for b in order1["blocked"]]
            == [b["tile"] for b in order2["blocked"]],
        "negative_controls": NEG,
        "wire_connections": {k: sum(1 for c in m["checked"]
                                     if c["checks"]["7_table_symbol"]["is_wire_connection"])
                             for k, m in results.items()},
        "state_counts": {k: {st: sum(1 for c in m["checked"] if c["state"] == st)
                              for st in ("confirmed_wire", "confirmed_non_wire",
                                         "undetermined")}
                          for k, m in results.items()},
        "classification_counts": {k: {cls: sum(1 for p in m["from_crossings"]
                                                if p["classification"]["class"] == cls)
                                      for cls in ("axis_aligned_straight", "text_stroke",
                                                  "wire_candidate", "unknown")}
                                  for k, m in results.items()},
        "old_pipeline_crossings": old,
    }
    (OUT / "tilewise_pilot_result_20261216.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    manifest = build_manifest(results, summary["overlap_identity"])
    (OUT / "tilewise_manifest_20261216.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print("manifest:", OUT / "tilewise_manifest_20261216.json")

    for k, m in results.items():
        print(k, "from", len(m["from_crossings"]), "to", len(m["to_crossings"]),
              "conn", len(m["checked"]),
              "pass", sum(1 for c in m["checked"] if c["overall"] == "pass"),
              "unknown", sum(1 for c in m["checked"] if c["overall"] == "unknown"),
              "fail", sum(1 for c in m["checked"] if c["overall"] == "fail"),
              "missing", len(m["missing"]), "unexpected", len(m["unexpected"]),
              "contention", len(m["contention"]))
    print("overlap diff:", {k: v["diff_px"] for k, v in summary["overlap_identity"].items()})
    print("order1 locked", [(l["tile"], l["lock_status"]) for l in order1["locked"]], "blocked", order1["blocked"])
    print("order2 locked", [(l["tile"], l["lock_status"]) for l in order2["locked"]], "blocked", order2["blocked"])
    print("state counts:", summary["state_counts"])
    print("orders consistent:", summary["orders_consistent"], "old:", old)
    print("wire connections:", summary["wire_connections"])
    print("classification:", summary["classification_counts"])
    print("negative:", json.dumps(NEG, ensure_ascii=False))
    print("overlay:", overlay_path)
    return summary

if __name__ == "__main__":
    main()
