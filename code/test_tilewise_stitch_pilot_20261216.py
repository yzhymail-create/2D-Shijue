# -*- coding: utf-8 -*-
"""逐块拼接试点回归测试（2026-12-16 GPT 复审 P1-1/P1-2 修正）。

两部分：
1. 直接执行算法函数（mask_side_pixels / tangent / clusters_1d /
   match_pts / line_crossings / match_boundary / run_order），
   含非对称像素夹具：正侧证据绝不能由负侧像素复制/镜像而来。
2. 已提交结果 JSON 的固定计数回归（结果由 main() 从冻结输入重生成）。
导入试点模块无副作用（不读图块数据），CI 无真实数据也能跑第 1 部分。
"""
import importlib.util
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "tilewise", ROOT / "code/tilewise_stitch_pilot_20261216.py")
tw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tw)
assert tw.INK == {} and tw.SKEL == {}, "导入模块不得加载图块数据"

# ---------- 1a. mask_side_pixels 非对称夹具（P1-1） ----------
# 21x21，边界列 bc=10，两线在边界点 (10,10) 相交。
# 负侧水平线、正侧斜线，两侧刻意不对称。
sub = np.zeros((21, 21), bool)
sub[10, :10] = True                     # 负侧水平线
for i in range(11):
    sub[10 + i, 10 + i] = True          # 正侧斜线（行随列增）
orig = sub.copy()

pos = tw.mask_side_pixels(sub, "x", "pos", 10)
assert np.array_equal(pos[:, 10:], orig[:, 10:]), "正侧必须是原始正侧像素"
assert not pos[:, :10].any(), "正侧掩膜须清掉负侧"
# 复制/镜像检出：负侧水平线若被复制到正侧，pos[10, 12:] 会有像素
assert not pos[10, 12:].any(), "负侧像素被复制到了正侧（P1-1 复发）"
neg = tw.mask_side_pixels(sub, "x", "neg", 10)
assert np.array_equal(neg[:, :11], orig[:, :11]), "负侧必须是原始负侧像素"
assert not neg[:, 11:].any(), "负侧掩膜须清掉正侧"
assert np.array_equal(sub, orig), "mask_side_pixels 不得改原数组"

# y 轴：图纸 y 正侧 = 图像行负侧（上半）；下半刻意放不同图案
suby = np.zeros((21, 21), bool)
suby[:11, 4] = True                     # 上半（y 正侧）竖线
suby[20, :] = True                      # 下半（y 负侧）水平线
posy = tw.mask_side_pixels(suby, "y", "pos", 10)
assert np.array_equal(posy[:11], suby[:11]) and not posy[11:].any()
assert not posy[20].any(), "y 负侧像素不得进入正侧证据"
negy = tw.mask_side_pixels(suby, "y", "neg", 10)
assert np.array_equal(negy[10:], suby[10:]) and not negy[:10].any()

for bad in (("x", "up"), ("z", "pos")):
    try:
        tw.mask_side_pixels(sub, bad[0], bad[1], 10)
        raise AssertionError(f"非法参数应报错 {bad}")
    except ValueError:
        pass

# 切线：正侧斜线（图像行随列增 = 图纸 y 随 x 减）角约 135 度，
# 负侧水平线约 0 度；两者必须不同，证明正侧切线来自正侧像素。
ang_pos = tw.tangent_deg_from_mask(pos)
ang_neg = tw.tangent_deg_from_mask(neg)
assert ang_pos is not None and abs(ang_pos - 135) < 6, ang_pos
assert ang_neg is not None and min(ang_neg, 180 - ang_neg) < 6, ang_neg
assert tw.tangent_deg_from_mask(np.zeros((5, 5), bool)) is None

# ---------- 1b. clusters_1d / match_pts ----------
assert tw.clusters_1d(np.array([], dtype=int)) == []
cl = tw.clusters_1d(np.array([10, 12, 100, 104]))
assert len(cl) == 2 and cl[0][1:] == (10, 12) and cl[1][1:] == (100, 104)

fp = [{"x": 0.0, "y": 10.0}, {"x": 0.0, "y": 20.0}, {"x": 0.0, "y": 30.0}]
tp = [{"x": 0.0, "y": 10.5}, {"x": 0.0, "y": 20.4}, {"x": 0.0, "y": 20.6},
      {"x": 0.0, "y": 99.0}]
conns, contention, missing, unexpected = tw.match_pts(fp, tp, "x")
assert len(conns) == 1 and conns[0][0]["y"] == 10.0
assert len(contention) == 1 and contention[0]["from"][0]["y"] == 20.0
assert [p["y"] for p in missing] == [30.0]
assert [p["y"] for p in unexpected] == [99.0]

# ---------- 1c. line_crossings / match_boundary 直测（合成骨架） ----------
# A 块 bbox 400x300 单位 *8px。共同边界 x=25920 -> A 内列 (25920-25550)*8=2960，
# B 内列 (25920-25890)*8=240。跨界行取 1200（y=1150-150=1000）。
# A 负侧水平线、正侧斜线；B 正侧水平线、负侧斜线——两侧图案刻意不同，
# 任一侧切线若由对侧复制，角度立刻露馅。
H, W = 300 * 8, 400 * 8
skel_a = np.zeros((H, W), bool)
skel_a[1200, 2900:2961] = True                       # A 负侧水平
for i in range(49):
    skel_a[1200 + i, 2960 + i] = True                # A 正侧斜线
skel_b = np.zeros((H, W), bool)
skel_b[1200, 240:301] = True                         # B 正侧水平
for i in range(49):
    skel_b[1200 - i, 240 - i] = True                 # B 负侧斜线
tw.SKEL.update({"A": skel_a, "B": skel_b})
tw.classify_crossing = lambda code, x, y, t=None, **kw: {"class": "wire_candidate"}

neg_a = tw.line_crossings("A", "x", 25920, 850, 1150, side="neg")
pos_a = tw.line_crossings("A", "x", 25920, 850, 1150, side="pos")
assert len(neg_a) == 1 and len(pos_a) == 1, (neg_a, pos_a)
assert min(neg_a[0]["tangent_deg"], 180 - neg_a[0]["tangent_deg"]) < 6, neg_a
assert abs(pos_a[0]["tangent_deg"] - 135) < 6, pos_a  # 正侧斜线，非负侧复制

m = tw.match_boundary("A", "B", "x", 25920, 850, 1150)
assert len(m["connections"]) == 1 and not m["missing"] and not m["unexpected"]
f_pt, t_pt = m["connections"][0]
assert min(f_pt["tangent_deg"], 180 - f_pt["tangent_deg"]) < 6, f_pt   # A 负侧水平
assert min(t_pt["tangent_deg"], 180 - t_pt["tangent_deg"]) < 6, t_pt   # B 正侧水平
tw.SKEL.clear()

# ---------- 1d. run_order 直测（合成边界结果） ----------
def _bound(checked, missing=()):
    return {"checked": checked, "missing": list(missing),
            "unexpected": [], "contention": []}

def _wire(x, y, geom="pass"):
    return {"from_pt": {"x": x, "y": y}, "geometry_overall": geom,
            "checks": {"7_table_symbol": {"is_wire_connection": True}}}

synth = {"A-B": _bound([_wire(1.0, 2.0)]), "A-C": _bound([]),
         "B-D": _bound([]), "C-D": _bound([_wire(3.0, 4.0, geom="fail")])}
o1 = tw.run_order(["A", "B", "C", "D"], synth)
assert [l["tile"] for l in o1["locked"]] == ["A", "B", "C"], o1
assert o1["blocked"] and o1["blocked"][0]["tile"] == "D", o1  # fail 阻断锁定
synth["C-D"] = _bound([_wire(3.0, 4.0)])
o2 = tw.run_order(["A", "C", "B", "D"], synth)
assert [l["tile"] for l in o2["locked"]] == ["A", "C", "B", "D"], o2
# 像素级扰动直测（P1-3）：错位真实墨迹数组，卷绕带清零
ink0 = np.zeros((100, 100), bool); ink0[50, 50] = True
sh = tw._shift_ink(ink0, "x", 5.0)   # y+5 单位 = 行上移 40px
assert sh[10, 50] and sh.sum() == 1
sh2 = tw._shift_ink(ink0, "y", 5.0)  # x+5 单位 = 列右移 40px
assert sh2[50, 90] and sh2.sum() == 1

# ---------- 2. 结果 JSON 回归（P1-1 修正后重生成的计数） ----------
r = json.loads((ROOT / "qa/tilewise_pilot_20261216/tilewise_pilot_result_20261216.json")
               .read_text(encoding="utf-8"))
assert r["orders_consistent"] is True
expect = {"A-B": 11, "A-C": 2, "B-D": 25, "C-D": 19}
for k, n in expect.items():
    mm = r["boundaries"][k]
    assert len(mm["connections"]) == n, (k, len(mm["connections"]))
    assert not mm["missing"] and not mm["unexpected"] and not mm["contention"], k
    for c in mm["connections"]:
        assert c["checks"]["4_line_number"]["verdict"] == "unknown", k
        assert "ink_px_from" in c["checks"]["3_ink_continuity"], k
        assert "contention_n" in c["checks"]["5_uniqueness"], k
        assert "missing_n" in c["checks"]["6_completeness"], k
# 正侧像素不再复制后：线束连接分布与锁定结论如实变化（旧 5/0/3/10、全锁定作废）
assert r["wire_connections"] == {"A-B": 4, "A-C": 0, "B-D": 3, "C-D": 11}, r["wire_connections"]
assert sum(r["classification_counts"][k]["axis_aligned_straight"] for k in expect) == 33
assert sum(r["classification_counts"][k]["text_stroke"] for k in expect) == 3
for k in expect:
    assert r["negative_controls"][k]["pixel_shift_5units"]["detected"] is True, k
    assert r["negative_controls"][k]["pixel_erase_one"]["detected"] is True, k
assert r["overlap_identity"]["A-B"]["diff_px"] == 0
# D 在两顺序均被 C-D 线束连接几何 fail/unknown 阻断，不再全锁定
assert [l["tile"] for l in r["order1"]["locked"]] == ["A", "B", "C"], r["order1"]
assert [l["tile"] for l in r["order2"]["locked"]] == ["A", "C", "B"], r["order2"]
assert r["order1"]["blocked"][0]["tile"] == "D" and r["order2"]["blocked"][0]["tile"] == "D"
print("PASS tilewise pilot: direct function tests (asymmetric fixture) + result regression")
