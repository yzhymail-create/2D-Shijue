# -*- coding: utf-8 -*-
"""逐块拼接 2x2 试点（2026-12-16）：几何走向层。
纯视觉：只读图块渲染 PNG 像素，不读 DXF 实体。
每块独立提取内边界跨界点；重叠带骨架连通性作匹配证据；
边界检查 7 项；A->B->C->D 与 A->C->B->D 两顺序对照；锁定/歧义清单。
"""
import json, math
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
    （表格线与轴向线束不可分，不冒充线束确认）；wire_candidate 其余（多为斜线）。"""
    x0, y0, x1, y1 = BBOX[code]
    col, row = int(round((x - x0) * PX)), int(round((y1 - y) * PX))
    lab = LABELS[code] if labels is None else labels; H, W = lab.shape
    r0, r1 = max(0, row - 16), min(H, row + 17)
    c0, c1 = max(0, col - 16), min(W, col + 17)
    ids = [i for i in np.unique(lab[r0:r1, c0:c1]) if i]
    if not ids:
        return {"class": "unknown", "reason": "邻域无墨迹连通域"}
    comp = COMP[code] if comp is None else comp
    cid = max(ids, key=lambda i: comp[i][0])
    area, w, h = comp[cid]
    ink = INK[code] if ink is None else ink
    # 骨架点可能不在墨迹上，取邻域最近墨迹行列算行程
    run_h = _run_len(ink[row], col) if ink[row, col] else 0
    run_v = _run_len(ink[:, col], row) if ink[row, col] else 0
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
    return {"class": cls, "comp_area_px": area, "comp_w_px": w, "comp_h_px": h,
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
    """骨架像素掩膜的切线角（图纸坐标，0-180 度）；像素 <8 返回 None。"""
    ys, xs = np.where(sub)
    if len(xs) < 8:
        return None
    pts = np.column_stack([xs + c0, ys + r0]).astype(float)
    pts -= pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    return math.degrees(math.atan2(-vt[0][1], vt[0][0])) % 180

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
    for center, clo, chi in clusters_1d(idx):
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
        ang = tangent_deg_from_mask(sub, c0, r0)
        dx, dy = to_drawing(code, col, row)
        out.append({"tile": code, "x": round(dx, 3), "y": round(dy, 3),
                    "tangent_deg": None if ang is None else round(ang, 1),
                    "span_px": chi - clo + 1,
                    "classification": classify_crossing(code, dx, dy, None if ang is None else round(ang,1), ink=ink, labels=labels, comp=comp)})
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
    pos = (lambda p: p["y"]) if axis == "x" else (lambda p: p["x"])
    conns, contention, missing, used = [], [], [], set()
    for fp in from_pts:
        cands = [tp for tp in to_pts if abs(pos(tp) - pos(fp)) <= 2.0]
        if not cands:
            missing.append(fp)
        elif len(cands) == 1 and id(cands[0]) not in used:
            conns.append((fp, cands[0])); used.add(id(cands[0]))
        else:
            contention.append({"from": [fp], "to": cands})
            for t in cands:
                used.add(id(t))
    unexpected = [tp for tp in to_pts if id(tp) not in used]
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
                            "verdict": "pass" if dist <= 0.25 else ("unknown" if dist <= 2.0 else "fail")}
    if fp["tangent_deg"] is None or tp["tangent_deg"] is None:
        checks["2_direction"] = {"verdict": "unknown", "reason": "切线量测缺失"}
    else:
        d = abs(fp["tangent_deg"] - tp["tangent_deg"]) % 180
        d = min(d, 180 - d)
        checks["2_direction"] = {"diff_deg": round(d, 1),
                                 "verdict": "pass" if d <= 20 else ("unknown" if d <= 40 else "fail")}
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
        "verdict": "pass" if ink_f >= 20 and ink_t >= 20 else "fail"}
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
    tbl = in_table(fp["tile"], fp["x"], fp["y"]) or in_table(tp["tile"], tp["x"], tp["y"])
    cls_f = fp["classification"]["class"]; cls_t = tp["classification"]["class"]
    wire = cls_f == "wire_candidate" and cls_t == "wire_candidate"
    checks["7_table_symbol"] = {
        "in_table_mask": tbl, "class_from": cls_f, "class_to": cls_t,
        "is_wire_connection": wire,
        "verdict": "pass" if wire else "unknown",
        "reason": None if wire else "跨界点分类非线束候选，不计入线束连接"}
    verdicts = [v["verdict"] for v in checks.values()]
    overall = "fail" if "fail" in verdicts else ("unknown" if "unknown" in verdicts else "pass")
    geom = [v["verdict"] for k, v in checks.items() if not k.startswith("4_")]
    geom_overall = "fail" if "fail" in geom else ("unknown" if "unknown" in geom else "pass")
    return {"from_pt": fp, "to_pt": tp, "checks": checks, "overall": overall,
            "geometry_overall": geom_overall}

# 四条内边界
BOUNDS = [("A", "B", "x", 25920, 850, 1150), ("A", "C", "y", 902, 25550, 25950),
          ("B", "D", "y", 902, 25890, 26290), ("C", "D", "x", 25920, 654, 954)]
results = {}

# ---------- 顺序拼接控制层 ----------
def run_order(order, results_map=None):
    """order 如 ['A','B','C','D']。返回锁定记录与最终连接集合。
    results_map 缺省用模块级 results（main 填充）；测试可注入合成结果。"""
    confirmed, locked, blocked, conn_set = [], [], [], set()
    edge_map = {("A", "B"): "A-B", ("A", "C"): "A-C", ("B", "D"): "B-D", ("C", "D"): "C-D"}
    for code in order:
        if not confirmed:
            confirmed.append(code); locked.append({"tile": code, "via": "起点", "version": 1})
            continue
        neigh = [c for c in confirmed if tuple(sorted((c, code))) in
                 [tuple(sorted(k)) for k in edge_map]]
        amb = []
        for nb in neigh:
            key = edge_map[tuple(sorted((nb, code)))]
            m = (results if results_map is None else results_map)[key]
            # unknown 阻断几何锁定（线号为第三层 deferred，不在此层判）；
            # 非线束分类连接不计入线束锁定判据，单独记录
            n_amb = len(m["missing"]) + len(m["unexpected"]) + len(m["contention"]) + \
                sum(1 for c in m["checked"]
                    if c["checks"]["7_table_symbol"]["is_wire_connection"]
                    and c["geometry_overall"] != "pass")
            if n_amb:
                amb.append({"boundary": key, "ambiguity_count": n_amb})
        if amb:
            blocked.append({"tile": code, "reason": amb})
        else:
            confirmed.append(code)
            locked.append({"tile": code, "via": neigh, "version": len(locked) + 1})
            for nb in neigh:
                key = edge_map[tuple(sorted((nb, code)))]
                for c in (results if results_map is None else results_map)[key]["checked"]:
                    if c["checks"]["7_table_symbol"]["is_wire_connection"]:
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
    不扰动坐标清单（2026-12-16 GPT P1-3）。"""
    from skimage.morphology import skeletonize
    cf, ct, axis, value, lo, hi = bound
    sf, st = SIDES[(cf, ct)]
    from_pts = line_crossings(cf, axis, value, lo, hi, side=sf)
    base_to = line_crossings(ct, axis, value, lo, hi, side=st)
    shifted_ink = _shift_ink(INK[ct], axis, 5.0)
    shifted_pts = line_crossings(ct, axis, value, lo, hi, side=st,
                                 skel=skeletonize(shifted_ink), ink=shifted_ink)
    c1 = match_pts(from_pts, shifted_pts, axis)
    erased_ink = INK[ct].copy()
    if base_to:
        x0, y0, x1, y1 = BBOX[ct]
        col = int(round((base_to[0]["x"] - x0) * PX))
        row = int(round((y1 - base_to[0]["y"]) * PX))
        erased_ink[max(0, row - 48):row + 49, max(0, col - 48):col + 49] = False
    erased_pts = line_crossings(ct, axis, value, lo, hi, side=st,
                                skel=skeletonize(erased_ink), ink=erased_ink)
    c2 = match_pts(from_pts, erased_pts, axis)
    return {
        "pixel_shift_5units": {"connections": len(c1[0]), "missing": len(c1[2]),
                               "unexpected": len(c1[3]),
                               "to_crossings_n": len(shifted_pts),
                               "detected": len(c1[2]) + len(c1[3]) > 0},
        "pixel_erase_one": {"connections": len(c2[0]), "missing": len(c2[2]),
                            "unexpected": len(c2[3]),
                            "to_crossings_n": len(erased_pts),
                            "detected": len(c2[2]) >= 1}}

def negative_controls():
    return {f"{b[0]}-{b[1]}": pixel_negative_control(b) for b in BOUNDS}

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
            col = {"pass": "green", "unknown": "blue", "fail": "red"}[c["overall"]]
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
        "orders_consistent": order1["connection_set"] == order2["connection_set"],
        "negative_controls": NEG,
        "wire_connections": {k: sum(1 for c in m["checked"]
                                     if c["checks"]["7_table_symbol"]["is_wire_connection"])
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

    for k, m in results.items():
        print(k, "from", len(m["from_crossings"]), "to", len(m["to_crossings"]),
              "conn", len(m["checked"]),
              "pass", sum(1 for c in m["checked"] if c["overall"] == "pass"),
              "unknown", sum(1 for c in m["checked"] if c["overall"] == "unknown"),
              "fail", sum(1 for c in m["checked"] if c["overall"] == "fail"),
              "missing", len(m["missing"]), "unexpected", len(m["unexpected"]),
              "contention", len(m["contention"]))
    print("overlap diff:", {k: v["diff_px"] for k, v in summary["overlap_identity"].items()})
    print("order1 locked", [l["tile"] for l in order1["locked"]], "blocked", order1["blocked"])
    print("order2 locked", [l["tile"] for l in order2["locked"]], "blocked", order2["blocked"])
    print("orders consistent:", summary["orders_consistent"], "old:", old)
    print("wire connections:", summary["wire_connections"])
    print("classification:", summary["classification_counts"])
    print("negative:", json.dumps(NEG, ensure_ascii=False))
    print("overlay:", overlay_path)
    return summary

if __name__ == "__main__":
    main()
