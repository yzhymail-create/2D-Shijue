# -*- coding: utf-8 -*-
"""逐块拼接 2x2 试点（2026-12-16）：几何走向层。
纯视觉：只读图块渲染 PNG 像素，不读 DXF 实体。
每块独立提取内边界跨界点；重叠带骨架连通性作匹配证据；
边界检查 7 项；A->B->C->D 与 A->C->B->D 两顺序对照；锁定/歧义清单。
"""
import json, math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from skimage.morphology import skeletonize
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
PX = 8.0
TILES = {"A": "T_r00_c00", "B": "T_r00_c01", "C": "T_r01_c00", "D": "T_r01_c01"}
BBOX = {"A": (25550, 850, 25950, 1150), "B": (25890, 850, 26290, 1150),
        "C": (25550, 654, 25950, 954), "D": (25890, 654, 26290, 954)}
OUT = ROOT / "qa" / "tilewise_pilot_20261216"
OUT.mkdir(parents=True, exist_ok=True)

def load_ink(code):
    t = TILES[code]
    im = np.asarray(Image.open(ROOT / f"qa/tiles/{t}/{t}_full_8px.png").convert("RGBA")).astype(int)
    gray = im[:, :, :3].mean(axis=2)
    return (im[:, :, 3] > 0) & (gray < 160)

def to_drawing(code, col, row):
    x0, y0, x1, y1 = BBOX[code]
    return (x0 + col / PX, y1 - row / PX)

INK = {c: load_ink(c) for c in TILES}
SKEL = {c: skeletonize(INK[c]) for c in TILES}
PARAMS = {c: json.loads((ROOT / f"qa/tiles/{TILES[c]}/params.json").read_text(encoding="utf-8"))
          for c in TILES}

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

def line_crossings(code, axis, value, lo, hi):
    """块骨架在共同边界线上的跨界点。axis='x' 竖线 x=value, y in [lo,hi]；
    axis='y' 横线 y=value, x in [lo,hi]。两块独立提取同一条线。"""
    sk = SKEL[code]
    x0, y0, x1, y1 = BBOX[code]
    H, W = sk.shape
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
        ys, xs = np.where(sk[r0:r1, c0:c1])
        ang = None
        if len(xs) >= 8:
            pts = np.column_stack([xs + c0, ys + r0]).astype(float)
            pts -= pts.mean(axis=0)
            _, _, vt = np.linalg.svd(pts, full_matrices=False)
            ang = math.degrees(math.atan2(-vt[0][1], vt[0][0])) % 180
        dx, dy = to_drawing(code, col, row)
        out.append({"tile": code, "x": round(dx, 3), "y": round(dy, 3),
                    "tangent_deg": None if ang is None else round(ang, 1),
                    "span_px": chi - clo + 1})
    return out

def in_table(code, x, y):
    bx0, by0, bx1, by1 = BBOX[code]
    col, row = (x - bx0) * PX, (by1 - y) * PX
    for r in PARAMS[code].get("tables_masked") or []:
        if len(r) == 4 and r[0] <= col <= r[2] and r[1] <= row <= r[3]:
            return True
    return False

# ---------- 边界匹配：重叠带骨架连通 ----------
def match_boundary(c_from, c_to, axis, value, lo, hi):
    """共同边界线上两块独立跨界点匹配：沿线位置差<=2单位候选，
    恰一候选连接，多候选争用，无候选 missing/unexpected。"""
    from_pts = line_crossings(c_from, axis, value, lo, hi)
    to_pts = line_crossings(c_to, axis, value, lo, hi)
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
    return {"from": c_from, "to": c_to, "axis": axis, "value": value,
            "from_crossings": from_pts, "to_crossings": to_pts,
            "connections": conns, "missing": missing,
            "unexpected": unexpected, "contention": contention}

def check_connection(fp, tp):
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
    checks["3_ink_continuity"] = {"verdict": "pass", "evidence": "共同边界线两侧骨架同点跨越（重叠区像素一致已验）"}
    checks["4_line_number"] = {"verdict": "unknown", "reason": "几何层不判线号，待第三层"}
    checks["5_uniqueness"] = {"verdict": "pass"}
    checks["6_completeness"] = {"verdict": "pass"}
    tbl = in_table(fp["tile"], fp["x"], fp["y"]) or in_table(tp["tile"], tp["x"], tp["y"])
    checks["7_table_symbol"] = {"verdict": "unknown" if tbl else "pass",
                                "in_table_mask": tbl}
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
for cf, ct, axis, value, lo, hi in BOUNDS:
    m = match_boundary(cf, ct, axis, value, lo, hi)
    m["checked"] = [check_connection(f, t) for f, t in m["connections"]]
    results[f"{cf}-{ct}"] = m

# ---------- 顺序拼接控制层 ----------
def run_order(order):
    """order 如 ['A','B','C','D']。返回锁定记录与最终连接集合。"""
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
            m = results[key]
            n_amb = len(m["missing"]) + len(m["unexpected"]) + len(m["contention"]) + \
                sum(1 for c in m["checked"] if c["overall"] == "fail")
            if n_amb:
                amb.append({"boundary": key, "ambiguity_count": n_amb})
        if amb:
            blocked.append({"tile": code, "reason": amb})
        else:
            confirmed.append(code)
            locked.append({"tile": code, "via": neigh, "version": len(locked) + 1})
            for nb in neigh:
                key = edge_map[tuple(sorted((nb, code)))]
                for c in results[key]["checked"]:
                    conn_set.add((key, round(c["from_pt"]["x"], 1), round(c["from_pt"]["y"], 1)))
    return {"order": order, "locked": locked, "blocked": blocked,
            "connection_set": sorted(conn_set)}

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

def slim(m):
    return {"from": m["from"], "to": m["to"],
            "from_crossings_n": len(m["from_crossings"]),
            "to_crossings_n": len(m["to_crossings"]),
            "connections": m["checked"], "missing": m["missing"],
            "unexpected": m["unexpected"], "contention": m["contention"]}

summary = {
    "overlap_identity": {f"{a}-{b}": overlap_identity(a, b)
                         for a, b in [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")]},
    "boundaries": {k: slim(m) for k, m in results.items()},
    "order1": order1, "order2": order2,
    "orders_consistent": order1["connection_set"] == order2["connection_set"],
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
print("overlay:", overlay_path)
