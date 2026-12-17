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
_orig_classify = tw.classify_crossing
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
tw.classify_crossing = _orig_classify

# ---------- 1d. run_order 直测（合成边界结果） ----------
def _bound(checked, missing=()):
    return {"checked": checked, "missing": list(missing),
            "unexpected": [], "contention": []}

def _wire(x, y, geom="pass"):
    return {"from_pt": {"x": x, "y": y}, "geometry_overall": geom,
            "state": "confirmed_wire" if geom == "pass" else "undetermined",
            "checks": {"7_table_symbol": {"is_wire_connection": True}}}

def _conn(x, y, state, geom="pass"):
    return {"from_pt": {"x": x, "y": y}, "geometry_overall": geom,
            "state": state,
            "checks": {"7_table_symbol": {"is_wire_connection": False}}}

synth = {"A-B": _bound([_wire(1.0, 2.0)]), "A-C": _bound([]),
         "B-D": _bound([]), "C-D": _bound([_wire(3.0, 4.0, geom="fail")])}
o1 = tw.run_order(["A", "B", "C", "D"], synth)
assert [l["tile"] for l in o1["locked"]] == ["A", "B", "C"], o1
assert o1["blocked"] and o1["blocked"][0]["tile"] == "D", o1  # fail 阻断锁定
synth["C-D"] = _bound([_wire(3.0, 4.0)])
o2 = tw.run_order(["A", "C", "B", "D"], synth)
assert [l["tile"] for l in o2["locked"]] == ["A", "C", "B", "D"], o2
# 三态锁定（2026-12-17）：起点无边界证据只给 provisional；
# 连接全部确认的块 formal；undetermined 阻断正式锁定只给 provisional；
# confirmed_non_wire 不阻断 formal
assert o2["locked"][0]["lock_status"] == "geometry_provisional", o2
assert all(l["lock_status"] == "formal" for l in o2["locked"][1:]), o2
synth2 = {"A-B": _bound([_conn(1.0, 2.0, "undetermined", geom="unknown")]),
          "A-C": _bound([_conn(1.0, 3.0, "confirmed_non_wire")]),
          "B-D": _bound([]), "C-D": _bound([_wire(3.0, 4.0)])}
o3 = tw.run_order(["A", "B", "C", "D"], synth2)
st3 = {l["tile"]: l["lock_status"] for l in o3["locked"]}
assert st3 == {"A": "geometry_provisional", "B": "geometry_provisional",
               "C": "formal", "D": "formal"}, o3
assert not o3["blocked"], o3  # undetermined 不硬阻断，只降 provisional
# connection_state 直测
assert tw.connection_state("wire_candidate", "wire_candidate", False, False, "pass")[0] == "confirmed_wire"
assert tw.connection_state("wire_candidate", "wire_candidate", False, False, "fail")[0] == "undetermined"
assert tw.connection_state("axis_aligned_straight", "axis_aligned_straight", True, True, "pass")[0] == "confirmed_non_wire"
# 轴向/文字无正面非线束证据（不在表格掩膜内）不得确认非线束
assert tw.connection_state("axis_aligned_straight", "axis_aligned_straight", False, False, "pass")[0] == "undetermined"
assert tw.connection_state("text_stroke", "text_stroke", False, False, "unknown")[0] == "undetermined"
assert tw.connection_state("axis_aligned_straight", "wire_candidate", False, False, "unknown")[0] == "undetermined"
assert tw.connection_state("axis_aligned_straight", "axis_aligned_straight", True, True, "fail")[0] == "undetermined"
# 表格内文字切线缺失致几何 unknown，不挡 confirmed_non_wire（Gimi 双查）
assert tw.connection_state("text_stroke", "text_stroke", True, True, "unknown")[0] == "confirmed_non_wire"
# 像素级扰动直测（P1-3）：错位真实墨迹数组，卷绕带清零
ink0 = np.zeros((100, 100), bool); ink0[50, 50] = True
sh = tw._shift_ink(ink0, "x", 5.0)   # y+5 单位 = 行上移 40px
assert sh[10, 50] and sh.sum() == 1
sh2 = tw._shift_ink(ink0, "y", 5.0)  # x+5 单位 = 列右移 40px
assert sh2[50, 90] and sh2.sum() == 1


# ---------- 1e. branch_tangent 支路隔离（第二轮 P1-1） ----------
# 目标斜线（种子 48,48 向西北，135 度）+ 不连通邻线；邻线长度变化
# 不得改变目标切线（旧窗口 PCA 会被长邻线主导）。
for neigh_len in (10, 47):
    sub_b = np.zeros((97, 97), bool)
    for i in range(41):
        sub_b[48 - i, 48 - i] = True            # 目标支路
    sub_b[20, 48 - neigh_len:48] = True         # 邻近水平线（不连通）
    deg, status, path_px = tw.branch_tangent(sub_b, (48, 48), (0.0, -1.0))
    assert status == "ok" and abs(deg - 135) < 6, (neigh_len, deg, status)
# 对称 Y 分叉：两条延续等优 -> ambiguous，不猜
sub_y = np.zeros((97, 97), bool)
for i in range(31):
    sub_y[48 - i, 48 - i] = True
    sub_y[48 + i, 48 - i] = True
deg, status, _ = tw.branch_tangent(sub_y, (48, 48), (0.0, -1.0))
assert deg is None and status == "ambiguous_branch", (deg, status)
# 十字交叉：直行延续唯一最优 -> 继续追踪，切线水平
sub_x = np.zeros((97, 97), bool)
sub_x[48, 8:49] = True
sub_x[8:89, 28] = True
deg, status, _ = tw.branch_tangent(sub_x, (48, 48), (0.0, -1.0))
assert status.startswith("ok") and min(deg, 180 - deg) < 6, (deg, status)

# ---------- 1f. classify_crossing 种子绑定（第二轮 P1-2） ----------
# A 块种子 (col400,row400) <=> x=25600, y=1100
def _classify_fixture(paint, comp):
    lab = np.zeros((2400, 3200), int)
    for cid, pts in paint.items():
        for r, c in pts:
            lab[r, c] = cid
    return tw.classify_crossing("A", 25600.0, 1100.0, 135.0,
                                ink=lab > 0, labels=lab, comp=comp)
diag = [(400 + i - 100, 400 + i - 100) for i in range(201)]  # 过种子斜线
table = [(390, c) for c in range(0, 801)]                    # 邻近大表格线
res = _classify_fixture({1: diag, 2: table},
                        {1: (201, 201, 201), 2: (801, 801, 1)})
assert res["class"] == "wire_candidate" and res["comp_id"] == 1, res
assert res["binding"] == "seed_component" and res["seed_dist_px"] == 0.0, res
# 文字贴近线束：小文字域在 5px 外，仍绑定种子所在线束域
text = [(395, 405), (396, 405), (397, 405)]
res = _classify_fixture({1: diag, 2: text},
                        {1: (201, 201, 201), 2: (3, 1, 3)})
assert res["class"] == "wire_candidate" and res["comp_id"] == 1, res
# 弧线样本：大包围盒 + 斜切线 -> wire_candidate
arc = [(400 + int(100 * np.sin(i / 30.0)), 300 + i) for i in range(201)]
arc.append((400, 400))
res = _classify_fixture({1: arc}, {1: (202, 201, 101)})
assert res["class"] == "wire_candidate", res
# 两域离种子等距 -> unknown，不按面积猜
res = _classify_fixture({1: [(400, 398)], 2: [(400, 402)]},
                        {1: (1, 1, 1), 2: (9999, 800, 10)})
assert res["class"] == "unknown" and res["binding"] == "ambiguous", res
# 短线束样本：小连通域判 text_stroke（已知局限，如实记录不冒充线束）
short = [(400 + i - 20, 400 + i - 20) for i in range(41)]
res = _classify_fixture({1: short}, {1: (41, 41, 41)})
assert res["class"] == "text_stroke", res

# ---------- 1g. match_pts 二部图全局匹配（第二轮 P1-3） ----------
# 贪心陷阱：fp1 有两候选、fp2 只有一个，存在唯一全局匹配
fp = [{"x": 0.0, "y": 10.0}, {"x": 0.0, "y": 12.5}]
tp = [{"x": 0.0, "y": 10.4}, {"x": 0.0, "y": 11.8}]
conns, contention, missing, unexpected = tw.match_pts(fp, tp, "x")
assert len(conns) == 2 and not contention and not missing and not unexpected, conns
assert {(a["y"], b["y"]) for a, b in conns} == {(10.0, 10.4), (12.5, 11.8)}
# 输入顺序不变性
conns2, contention2, _, _ = tw.match_pts(fp[::-1], tp[::-1], "x")
assert {(a["y"], b["y"]) for a, b in conns2} == {(10.0, 10.4), (12.5, 11.8)}
assert not contention2
# 多解：一个 from 两个等价 to -> contention，解数 2，不接受任何一对
conns, contention, missing, unexpected = tw.match_pts(
    [{"x": 0.0, "y": 10.0}],
    [{"x": 0.0, "y": 9.5}, {"x": 0.0, "y": 10.5}], "x")
assert not conns and len(contention) == 1, (conns, contention)
assert contention[0]["solutions_n"] == 2
assert len(contention[0]["candidate_edges"]) == 2
assert not missing and not unexpected
# 零解：无候选 -> missing/unexpected
conns, contention, missing, unexpected = tw.match_pts(
    [{"x": 0.0, "y": 0.0}], [{"x": 0.0, "y": 50.0}], "x")
assert not conns and not contention
assert [p["y"] for p in missing] == [0.0]
assert [p["y"] for p in unexpected] == [50.0]

# ---------- 1h. 线束接续成套正负例（第二轮 P1-4，合成像素） ----------
def _synth_pair(b_paint):
    """A 负侧斜线束跨 x=25920（行1200）；B 正侧按 b_paint 绘制。"""
    ink_a = np.zeros((H, W), bool)
    for i in range(201):
        ink_a[1000 + i, 2760 + i] = True        # A 斜线，种子 (1200,2960)
    ink_b = np.zeros((H, W), bool)
    b_paint(ink_b)
    fa = tw.line_crossings("A", "x", 25920, 850, 1150, side="neg",
                           skel=ink_a, ink=ink_a)
    fb = tw.line_crossings("B", "x", 25920, 850, 1150, side="pos",
                           skel=ink_b, ink=ink_b)
    return fa, fb
# 阳性：B 斜线接续 -> 两侧 wire_candidate 且唯一匹配
fa, fb = _synth_pair(lambda b: [b.__setitem__((1200 + i, 240 + i), True)
                                for i in range(201)])
conns, contention, missing, unexpected = tw.match_pts(fa, fb, "x")
assert len(conns) == 1 and not contention and not missing, (fa, fb)
assert conns[0][0]["classification"]["class"] == "wire_candidate", conns
assert conns[0][1]["classification"]["class"] == "wire_candidate", conns
# 负例-断线：B 无像素 -> missing，不连接
fa, fb = _synth_pair(lambda b: None)
conns, contention, missing, unexpected = tw.match_pts(fa, fb, "x")
assert not conns and len(missing) == 1 and not fb, (conns, missing)
# 负例-邻线诱导：B 只有邻近水平表格线（差 1.25 单位在匹配容差内）
# 几何上成候选，但分类非线束 -> 不计线束连接
fa, fb = _synth_pair(lambda b: b.__setitem__((1190, slice(240, 1041)), True))
conns, contention, missing, unexpected = tw.match_pts(fa, fb, "x")
assert len(conns) == 1, (fa, fb)
assert conns[0][1]["classification"]["class"] == "axis_aligned_straight", conns
# 负例-表格线假接续：两侧水平长线 -> 均 axis_aligned，不冒充线束
ink_a = np.zeros((H, W), bool); ink_a[1200, 2160:2961] = True
ink_b = np.zeros((H, W), bool); ink_b[1200, 240:1041] = True
fa = tw.line_crossings("A", "x", 25920, 850, 1150, side="neg",
                       skel=ink_a, ink=ink_a)
fb = tw.line_crossings("B", "x", 25920, 850, 1150, side="pos",
                       skel=ink_b, ink=ink_b)
conns, contention, missing, unexpected = tw.match_pts(fa, fb, "x")
assert len(conns) == 1, (fa, fb)
assert all(p["classification"]["class"] == "axis_aligned_straight"
           for p in conns[0]), conns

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
# 第二轮四 P1 修正后：旧线束连接 4/0/3/11 多为窗口 PCA 切线 +
# 最大连通域分类造成的表格/文字误判，作废；真线束候选只剩 C-D 2 条
assert r["wire_connections"] == {"A-B": 0, "A-C": 0, "B-D": 0, "C-D": 2}, r["wire_connections"]
assert sum(r["classification_counts"][k]["axis_aligned_straight"] for k in expect) == 41
assert sum(r["classification_counts"][k]["text_stroke"] for k in expect) == 14
assert sum(r["classification_counts"][k]["wire_candidate"] for k in expect) == 2
for k in expect:
    assert r["negative_controls"][k]["pixel_shift_5units"]["detected"] is True, k
    for c in r["boundaries"][k]["connections"]:
        for p in (c["from_pt"], c["to_pt"]):
            assert p["port_id"] and len(p["evidence_sha256"]) == 64, p
            assert p["tangent_status"], p
            assert p["classification"]["binding"] == "seed_component", p
# 擦除负例只对真实线束候选连接做（C-D）；其余边界如实 not_applicable
assert r["negative_controls"]["C-D"]["pixel_erase_wire"]["detected"] is True
assert r["negative_controls"]["C-D"]["pixel_erase_wire"]["target_class_to"] == "wire_candidate"
for k in ("A-B", "A-C", "B-D"):
    assert r["negative_controls"][k]["pixel_erase_wire"]["status"] == "not_applicable", k
assert r["overlap_identity"]["A-B"]["diff_px"] == 0
# 三态判据（2026-12-17 GPT 裁定）：confirmed_wire 只剩 C-D 2 条；
# 无正面非线束证据，confirmed_non_wire=0，其余 55 条 undetermined；
# 无法判断阻断正式锁定，四块两顺序均只给 geometry_provisional，
# D 保持 provisional 如实标注；无硬阻断
assert r["state_counts"] == {
    "A-B": {"confirmed_wire": 0, "confirmed_non_wire": 0, "undetermined": 11},
    "A-C": {"confirmed_wire": 0, "confirmed_non_wire": 0, "undetermined": 2},
    "B-D": {"confirmed_wire": 0, "confirmed_non_wire": 0, "undetermined": 25},
    "C-D": {"confirmed_wire": 2, "confirmed_non_wire": 0, "undetermined": 17}}, r["state_counts"]
for o in (r["order1"], r["order2"]):
    assert [l["tile"] for l in o["locked"]] in (["A", "B", "C", "D"], ["A", "C", "B", "D"]), o
    assert all(l["lock_status"] == "geometry_provisional" for l in o["locked"]), o
    assert not o["blocked"], o
for k in expect:
    for c in r["boundaries"][k]["connections"]:
        assert c["state"] in ("confirmed_wire", "confirmed_non_wire", "undetermined"), c
        assert c["state_reason"], c
# 冻结 manifest 在仓：网格/seam/core ownership/端口证据齐全
mf = json.loads((ROOT / "qa/tilewise_pilot_20261216/tilewise_manifest_20261216.json")
                .read_text(encoding="utf-8"))
assert mf["grid"] == {"tile_units": [400, 300], "overlap_units": 60,
                      "step_units": [340, 240], "seam": "overlap_midline"}
assert mf["tiles"]["A"]["core_ownership_drawing"] == [25550, 902, 25920, 1150]
# 切割前冻结规则入 manifest：三态/锁定判据/容差标定
assert mf["manifest_version"].endswith("r3-tristate"), mf["manifest_version"]
pcr = mf["pre_cut_rules"]
assert set(pcr["connection_states"]) == {"confirmed_wire", "confirmed_non_wire", "undetermined"}
assert set(pcr["lock_criteria"]) == {"blocked", "formal", "geometry_provisional"}
assert pcr["tolerance_calibration"]["direction_pass_deg"]["value"] == 6.0
assert pcr["tolerance_calibration"]["direction_fail_deg"]["value"] == 45.0
assert len(mf["adjacency"]) == 4 and set(mf["ports"]) == set(expect)
print("PASS tilewise pilot: direct function tests (asymmetric fixture) + result regression")
