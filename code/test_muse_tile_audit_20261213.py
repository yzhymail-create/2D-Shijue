# -*- coding: utf-8 -*-
"""GPT 复核 F1/F3/F7 修正的单元测试（2026-12-13，卡 A；F2 逐行核对与
F6 表横线裁切证据测试 2026-12-13 补入）。

只测纯函数（pair_segment_endpoints / interpolate_polyline /
assign_pilot_pairs / check_boundary_rows）与裁切函数
（make_table_rule_crops，用临时目录假 overlay），不读图块文件、
不跑 65 块全量审计。
用法：python3 code/test_muse_tile_audit_20261213.py（项目根目录运行）
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/home/hatch/workspace/.pylibs")

import numpy as np

import muse_tile_audit_20261213 as mta

N_PASS = 0
FAIL = []


def ok(cond, msg):
    global N_PASS
    if cond:
        N_PASS += 1
        print("PASS", msg)
    else:
        FAIL.append(msg)
        print("FAIL", msg)


def arr(x, y):
    return np.array([float(x), float(y)], dtype=np.float32)


# ---------- F1：端点按 end_nodes 配对 ----------
nodes = {"A": arr(2, 0), "B": arr(98, 0)}
paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "B"], nodes, [False, False], (2400, 3200))
ok(len(paired) == 2 and unpaired == [], "F1 直连：两端都配对、无未配对")
ok(paired[0]["declared_node_id"] == "A" and abs(paired[0]["dist_px"] - 2.0) < 1e-6,
   "F1 直连：端点0配声明节点A 距离2")
ok(paired[0]["assignment"] == "straight", "F1 直连：分配为 straight")

nodes_swap = {"A": arr(98, 0), "B": arr(2, 0)}
paired, _ = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "B"], nodes_swap, [False, False], (2400, 3200))
ok(paired[0]["declared_node_id"] == "B" and paired[0]["assignment"] == "swapped",
   "F1 反向：路径方向反转时取交换分配，端点0配B")
ok(abs(paired[0]["dist_px"] - 2.0) < 1e-6 and abs(paired[1]["dist_px"] - 2.0) < 1e-6,
   "F1 反向：交换后两端距离均为2")

# 最近任意节点陷阱：未声明节点 C 距端点0仅 1px，声明节点 A 距 10px；
# 旧法（最近任意节点）会判通过，新法必须按声明节点 A 计 10px。
nodes_trap = {"A": arr(10, 0), "B": arr(100, 0), "C": arr(1, 0)}
paired, _ = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "B"], nodes_trap, [False, False], (2400, 3200))
ok(paired[0]["declared_node_id"] == "A" and abs(paired[0]["dist_px"] - 10.0) < 1e-6,
   "F1 陷阱：不取最近任意节点C（1px），按声明节点A计10px")

paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "ZZ"], nodes, [False, False], (2400, 3200))
ok(len(paired) == 1 and paired[0]["end_index"] == 0
   and paired[0]["declared_node_id"] == "A"
   and abs(paired[0]["dist_px"] - 2.0) < 1e-6
   and len(unpaired) == 1 and unpaired[0]["reason"] == "missing_node",
   "F1 缺节点：仅一端声明节点缺失时另一端仍配对量测，缺失端记 missing_node")

paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["ZZ", "YY"], nodes, [False, False], (2400, 3200))
ok(paired == [] and len(unpaired) == 2
   and {u["reason"] for u in unpaired} == {"missing_node"},
   "F1 缺节点：两端声明节点都缺失时整段不配对，记两条 missing_node")

paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "A"], nodes, [False, False], (2400, 3200))
ok(len(paired) == 2 and paired[0]["assignment"] == "duplicate"
   and abs(paired[0]["dist_px"] - 2.0) < 1e-6
   and abs(paired[1]["dist_px"] - 98.0) < 1e-6
   and len(unpaired) == 1 and unpaired[0]["reason"] == "duplicate_node",
   "F1 重复节点：两端同声明一节点时两端各测距该节点，并仍记 duplicate_node")

paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A"], nodes, [False, False], (2400, 3200))
ok(paired == [] and unpaired[0]["reason"] == "end_nodes_count",
   "F1 数量不对：end_nodes 不是 2 个记 end_nodes_count")

nodes_oob = {"A": arr(9999, 0), "B": arr(98, 0)}
paired, unpaired = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "B"], nodes_oob, [False, False], (2400, 3200))
ok(len(paired) == 1 and paired[0]["end_index"] == 1
   and paired[0]["declared_node_id"] == "B"
   and abs(paired[0]["dist_px"] - 2.0) < 1e-6
   and len(unpaired) == 1 and unpaired[0]["reason"] == "out_of_bounds",
   "F1 越界：仅一端声明节点越界时另一端仍配对量测，越界端记 out_of_bounds")

# 一端边界出口：出口端不配对，另一端在两个声明节点中择优配对。
nodes_exit = {"A": arr(100, 0), "B": arr(5, 0)}
paired, _ = mta.pair_segment_endpoints(
    [arr(2, 0), arr(100, 0)], ["A", "B"], nodes_exit, [True, False], (2400, 3200))
ok(len(paired) == 1 and paired[0]["end_index"] == 1
   and paired[0]["declared_node_id"] == "A"
   and abs(paired[0]["dist_px"]) < 1e-6,
   "F1 出口端：贴边端跳过，非出口端在声明节点中择优配对")

paired, _ = mta.pair_segment_endpoints(
    [arr(2, 0), arr(3199, 0)], ["A", "B"], nodes, [True, True], (2400, 3200))
ok(paired == [], "F1 两端都出口：无配对")

# 中-3 分歧情形：出口端 0 若参与方向判定会选 swapped（距 B 60px < 距 A
# 100px），非出口端 1 选 straight（距 B 40px < 距 A 141.4px）；现规则
# 只按非出口端择优，出口端不参与方向判定，端 1 配 B、距离 40px。
nodes_div = {"A": arr(0, 100), "B": arr(60, 0)}
paired, _ = mta.pair_segment_endpoints(
    [arr(0, 0), arr(100, 0)], ["A", "B"], nodes_div, [True, False], (2400, 3200))
ok(len(paired) == 1 and paired[0]["end_index"] == 1
   and paired[0]["declared_node_id"] == "B"
   and paired[0]["assignment"] == "straight"
   and abs(paired[0]["dist_px"] - 40.0) < 1e-6,
   "F1 出口端分歧：两端选择不一致时只按非出口端择优，出口端不参与方向判定")

# ---------- F7：折线插值 ----------
pts = mta.interpolate_polyline(np.array([[0.0, 0.0], [10.0, 0.0]], dtype=np.float32), step=1.0)
ok(len(pts) == 11 and abs(pts[0][0]) < 1e-6 and abs(pts[-1][0] - 10.0) < 1e-6,
   "F7 直线：10px 线按1px插值出11点，首尾保留")
gaps = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
ok(float(gaps.max()) <= 1.0 + 1e-6, "F7 直线：插值后相邻点间距<=1px")

pts = mta.interpolate_polyline(np.array([[0.0, 0.0], [3.0, 4.0]], dtype=np.float32), step=1.0)
ok(len(pts) == 6, "F7 斜线：长5px按1px插值出6点")
pts = mta.interpolate_polyline(np.array([[0.0, 0.0], [5.0, 0.0], [12.0, 0.0]], dtype=np.float32), step=2.0)
gaps = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
ok(float(gaps.max()) <= 2.0 + 1e-6 and abs(pts[-1][0] - 12.0) < 1e-6,
   "F7 折线：多段折线按2px插值，间距<=2px且终点保留")
pts = mta.interpolate_polyline(np.array([[7.0, 7.0]], dtype=np.float32))
ok(len(pts) == 1, "F7 单点：不插值、原样返回")

# Y8c/低-5b：连续重复点（零长子段）去重后插值，不崩、首尾保留、间距<=1px。
pts = mta.interpolate_polyline(
    np.array([[0.0, 0.0], [0.0, 0.0], [5.0, 0.0], [5.0, 0.0], [10.0, 0.0]],
             dtype=np.float32), step=1.0)
ok(len(pts) == 11 and abs(pts[0][0]) < 1e-6 and abs(pts[-1][0] - 10.0) < 1e-6
   and float(np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1])).max()) <= 1.0 + 1e-6,
   "F7 零长子段：连续重复点去重后插值出11点，首尾保留、间距<=1px")
pts = mta.interpolate_polyline(
    np.array([[0.0, 0.0], [5.0, 0.0], [5.0, 0.0], [5.0, 5.0]], dtype=np.float32),
    step=1.0)
ok(len(pts) == 11 and abs(pts[-1][1] - 5.0) < 1e-6,
   "F7 零长子段：中间重复点不崩、总长 10px 插值出11点")

# ---------- F3：试点一对一分配 ----------
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0)), ("T2", (10.0, 0.0))],
    [("M1", (1.0, 0.0)), ("M2", (11.0, 0.0))], tol=160.0)
ok(res["pairs"] == {"T1": {"machine_id": "M1", "dist_px": 1.0},
                    "T2": {"machine_id": "M2", "dist_px": 1.0}},
   "F3 正常：两对一对一配对，距离正确")
ok(res["unmatched_truth"] == [] and res["unmatched_machine"] == [],
   "F3 正常：无未匹配")
ok(res["method"] in ("hungarian_scipy", "greedy_fallback_no_scipy",
                    "greedy_fallback_scipy_error"),
   "F3 方法：注明 Hungarian 或贪心 fallback（%s）" % res["method"])

# 争抢：两个真值节点最近的都是同一机器节点，只能一人配上
# （另一机器节点在容差外，不可配）。
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0)), ("T2", (2.0, 0.0))],
    [("M1", (1.0, 0.0)), ("M2", (500.0, 0.0))], tol=160.0)
ok(len(res["pairs"]) == 1 and len(res["unmatched_truth"]) == 1,
   "F3 争抢：同一机器节点只配给一个真值节点，另一真值节点未匹配")
ok(set(res["contested"]) == {"T1", "T2"} and res["contested"]["T1"] == "M1",
   "F3 争抢：contested 记下两个真值节点共享的最近机器节点")
ok(res["unmatched_machine"] == ["M2"], "F3 争抢：未匹配机器节点列出")

res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0))], [("M1", (500.0, 0.0))], tol=160.0)
ok(res["pairs"] == {} and res["unmatched_truth"] == ["T1"],
   "F3 容差外：超160px不配对，记未匹配")

res = mta.assign_pilot_pairs([], [("M1", (0.0, 0.0))], tol=160.0)
ok(res["pairs"] == {} and res["unmatched_machine"] == ["M1"],
   "F3 空真值：无配对，机器节点全未匹配")

# 低-3 增广路反例：贪心按距离升序先取 T1-M1（1px），堵死 T2（其唯一
# 容差内机器节点 M1 已被占、M2 在容差外），只配 1 对；Hungarian 用
# T1-M2（150px）+ T2-M1（99px）配 2 对，证明全局最优性。
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0)), ("T2", (100.0, 0.0))],
    [("M1", (1.0, 0.0)), ("M2", (-150.0, 0.0))], tol=160.0)
ok(len(res["pairs"]) == 2
   and res["pairs"]["T1"]["machine_id"] == "M2"
   and res["pairs"]["T2"]["machine_id"] == "M1",
   "F3 增广路：Hungarian 配 2 对（T1-M2、T2-M1），优于贪心的 1 对")

# Y8b/低-3：scipy 求解抛错时退回贪心（同一增广路反例只配 1 对），
# 方法名与“scipy 不可用”区分；ImportError 路径另测。
import scipy.optimize as _so
_orig_lsa = _so.linear_sum_assignment


def _boom_lsa(*a, **k):
    raise RuntimeError("scipy 损坏模拟")


_so.linear_sum_assignment = _boom_lsa
try:
    res_g = mta.assign_pilot_pairs(
        [("T1", (0.0, 0.0)), ("T2", (100.0, 0.0))],
        [("M1", (1.0, 0.0)), ("M2", (-150.0, 0.0))], tol=160.0)
finally:
    _so.linear_sum_assignment = _orig_lsa
ok(res_g["method"] == "greedy_fallback_scipy_error" and len(res_g["pairs"]) == 1
   and res_g["pairs"]["T1"]["machine_id"] == "M1",
   "F3 贪心 fallback：scipy 求解抛错时退回贪心并注明方法")

import sys as _sys
_saved_so = _sys.modules.get("scipy.optimize")
_sys.modules["scipy.optimize"] = None
try:
    res_ie = mta.assign_pilot_pairs(
        [("T1", (0.0, 0.0))], [("M1", (1.0, 0.0))], tol=160.0)
finally:
    if _saved_so is None:
        del _sys.modules["scipy.optimize"]
    else:
        _sys.modules["scipy.optimize"] = _saved_so
ok(res_ie["method"] == "greedy_fallback_no_scipy"
   and res_ie["pairs"] == {"T1": {"machine_id": "M1", "dist_px": 1.0}},
   "F3 贪心 fallback：scipy 不可用（ImportError）时退回贪心")

# 低-3 容差边界：159.9 配对、160.0 配对（<= 容差）、160.1 不配对。
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0))], [("M1", (159.9, 0.0))], tol=160.0)
ok(len(res["pairs"]) == 1, "F3 容差边界：159.9px 在 160px 容差内配对")
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0))], [("M1", (160.0, 0.0))], tol=160.0)
ok(len(res["pairs"]) == 1, "F3 容差边界：恰 160.0px 配对（<= 容差）")
res = mta.assign_pilot_pairs(
    [("T1", (0.0, 0.0))], [("M1", (160.1, 0.0))], tol=160.0)
ok(res["pairs"] == {} and res["unmatched_truth"] == ["T1"],
   "F3 容差边界：160.1px 超容差不配对")

# 低-3 冻结一致性：pilot_recount 与冻结 12 对一致、0 分歧、0 缺失。
_pr = mta.pilot_recount()
ok(_pr["position_match_consistent"] is True and len(_pr["agree"]) == 12
   and len(_pr["disagree"]) == 0 and len(_pr["missing_vs_frozen"]) == 0,
   "F3 冻结一致性：pilot_recount 与冻结 12 对一致、0 分歧、0 缺失")
ok(_pr["position_pairs_recounted"] == 21
   and _pr["assignment_method"] == "hungarian_scipy",
   "F3 冻结一致性：重数 21 对、方法 hungarian_scipy")

# ---------- Y8a：试点重数失败不中断整轮 ----------
_orig_pr = mta.pilot_recount
try:
    mta.pilot_recount = lambda: {"position_pairs_recounted": 21}
    _r, _log = {}, {}
    ok(mta._attach_pilot_recount(_r, _log) == {"position_pairs_recounted": 21}
       and _r["T_r03_c04"]["pilot_recount"] == {"position_pairs_recounted": 21}
       and "pilot_recount_error" not in _log,
       "Y8a 试点挂接：成功时挂上 pilot_recount，不记错")

    def _boom_pr():
        raise RuntimeError("试点输入缺失模拟")

    mta.pilot_recount = _boom_pr
    _r, _log = {"T_r03_c04": {"status": "done"}}, {}
    ok(mta._attach_pilot_recount(_r, _log) is None
       and "pilot_recount_error" in _log
       and "pilot_recount_error" in _r["T_r03_c04"],
       "Y8a 试点挂接：失败时记错不抛错，不丢整轮结果")
    _r, _log = {}, {}
    ok(mta._attach_pilot_recount(_r, _log) is None
       and _r["T_r03_c04"]["pilot_recount_error"].startswith("RuntimeError"),
       "Y8a 试点挂接：T_r03_c04 不在结果里时仍建记录、不抛 KeyError")
finally:
    mta.pilot_recount = _orig_pr

# ---------- F2：边界逐方向邻块核对（check_boundary_rows） ----------
import cv2
import tempfile

_BBOX = [0.0, 0.0, 400.0, 300.0]  # 本块
_NBRS = {"E": "NB_E", "N": "NB_N"}
_ALL_BBOX = {"NB_E": [400.0, 0.0, 800.0, 300.0],
             "NB_N": [0.0, 300.0, 400.0, 600.0]}

# 低-8：距离阵用梯度阵（非常数），断言具体像素距离值以锁定 (dx, dy)
# -> (px, py) 坐标变换（y 翻转、x/y 颠倒写错时常数阵测不出来）。
_GRAD = np.fromfunction(lambda y, x: x * 0.01 + y * 0.001, (2400, 3200),
                        dtype=np.float32)
_RGRAD = np.fromfunction(lambda y, x: (3199 - x) * 0.01 + y * 0.001,
                         (2400, 3200), dtype=np.float32)
_INF = np.full((2400, 3200), np.inf, dtype=np.float32)


def _dist_for(dists):
    return lambda nb: dists[nb]


def _mk_dists():
    return {"NB_E": _GRAD, "NB_N": _GRAD}


rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X1", "drawing": [400.0, 150.0], "sides": ["E"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(len(rows) == 1 and len(gaps) == 0 and outer == [],
   "F2 单方向通过：E 向邻块距离 1.2px 不记断线")
ok(rows[0]["neighbor_tile"] == "NB_E" and abs(rows[0]["dist_px"] - 1.2) < 0.05
   and rows[0]["threshold_px"] == 5.0 and rows[0]["neighbor_skel_empty"] is False,
   "F2 单方向通过：行含邻块、距离、阈值、骨架非空")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X2", "drawing": [200.0, 301.0], "sides": ["N"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(len(rows) == 1 and len(gaps) == 1 and gaps[0]["side"] == "N"
   and abs(gaps[0]["dist_px"] - 18.4) < 0.05,
   "F2 单方向断线：N 向邻块距离 18.4px 记断线（梯度阵锁定 y 翻转）")

# 角点两方向：E 通过（映射在界内）、N 断线（映射越界，越界偏移 +
# 边缘距离 = 35.8px）——旧版跨邻块取 min 会吞掉 N 的断线。
rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X3", "drawing": [400.0, 300.0], "sides": ["E", "N"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(len(rows) == 2 and len(gaps) == 1 and gaps[0]["side"] == "N",
   "F2 角点：两方向各记一行，通过行不吞掉断线行")
ok({r["side"] for r in rows} == {"E", "N"}
   and rows[0]["neighbor_tile"] != rows[1]["neighbor_tile"],
   "F2 角点：两行分属不同邻块")
ok(rows[0]["mapped_out_of_range"] is False
   and rows[1]["mapped_out_of_range"] is True
   and abs(rows[1]["dist_px"] - 35.8) < 0.1,
   "F2 角点：N 向映射越界标出（有效距离 35.8px），E 向在界内")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X4", "drawing": [0.0, 150.0], "sides": ["W"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(rows == [] and gaps == [] and len(outer) == 1 and outer[0]["side"] == "W",
   "F2 无邻块：W 向无 manifest 相邻块记 outer，不记行")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X5", "drawing": [400.0, 150.0], "sides": []}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(len(rows) == 1 and rows[0]["side"] == "E" and rows[0]["neighbor_tile"] == "NB_E"
   and abs(rows[0]["dist_px"] - 1.2) < 0.05,
   "F2 sides 缺失：按图纸坐标与本块 bbox 边推导方向 E")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X6", "drawing": [400.0, 150.0], "sides": ["E"]}],
    _BBOX, _NBRS, _ALL_BBOX,
    _dist_for({"NB_E": _INF, "NB_N": _GRAD}))
ok(len(gaps) == 1 and gaps[0]["dist_px"] is None
   and gaps[0]["neighbor_skel_empty"] is True,
   "F2 骨架为空：邻块骨架全 inf 时距离记空、骨架为空、记断线")

# 中-4：越界时有效距离 = 越界偏移 + 边缘骨架距离，不以夹取点距离
# 直接判通过。反向梯度阵使边缘距离为 1.2px：越界 5px → 6.2px 记断线，
# 越界 3px → 4.2px 在容差内不记断线（边界两侧各一例）。
rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X7a", "drawing": [800.5, 150.0], "sides": ["E"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for({"NB_E": _RGRAD, "NB_N": _GRAD}))
ok(len(rows) == 1 and rows[0]["mapped_out_of_range"] is True
   and abs(rows[0]["dist_px"] - 6.2) < 0.05 and len(gaps) == 1,
   "F2 越界映射：越界 5px + 边缘 1.2px = 6.2px 记断线，不以夹取点判通过")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X7b", "drawing": [800.25, 150.0], "sides": ["E"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for({"NB_E": _RGRAD, "NB_N": _GRAD}))
ok(len(rows) == 1 and rows[0]["mapped_out_of_range"] is True
   and abs(rows[0]["dist_px"] - 4.2) < 0.05 and gaps == [],
   "F2 越界映射：越界 3px + 边缘 1.2px = 4.2px 在容差内不记断线")

# ---------- 冷读 Y8/Y10：边界核对守卫 ----------
rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X8", "drawing": [400.0, 150.0], "sides": ["E", "E"]}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(len(rows) == 1 and len(gaps) == 0 and abs(rows[0]["dist_px"] - 1.2) < 0.05,
   "Y8 重复方向：sides [E, E] 只记一行，不 double-count")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X9", "drawing": [400.0, 150.0], "sides": ["E"]}],
    _BBOX, {"E": "NB_X"}, _ALL_BBOX, _dist_for(_mk_dists()))
ok(rows == [] and gaps == [] and len(outer) == 1
   and outer[0].get("neighbor_missing") is True
   and outer[0].get("neighbor_tile") == "NB_X",
   "Y10 邻块缺失：neighbors 指向 manifest 之外的块时记 outer，不抛 KeyError")

rows, gaps, outer = mta.check_boundary_rows(
    [{"local_id": "X10", "drawing": [200.0, 150.0], "sides": []}],
    _BBOX, _NBRS, _ALL_BBOX, _dist_for(_mk_dists()))
ok(rows == [] and gaps == [] and len(outer) == 1
   and outer[0].get("reason") == "sides_missing_uninferable"
   and outer[0].get("side") is None,
   "Gimi 🟡-5 sides 推导不出：块中心点无方向时记 outer，不静默丢弃")

# ---------- F6：表横线逐条裁切证据（make_table_rule_crops） ----------
_tmp = tempfile.mkdtemp()
_old_pkg, _old_out = mta.PKG, mta.OUTDIR
mta.PKG = Path(_tmp) / "pkg"
mta.OUTDIR = Path(_tmp) / "out"
try:
    (mta.PKG / "T_r04_c06").mkdir(parents=True)
    _ov = np.full((600, 800, 3), 128, dtype=np.uint8)
    cv2.imwrite(str(mta.PKG / "T_r04_c06" / "T_r04_c06_overlay.png"), _ov)
    _fake = {"T_r04_c06": {"table_rules": [
        {"center_px": [400.0, 300.0], "bbox_px": [100, 300, 600, 1],
         "area_px": 600, "manual_check_status": "待人工确认"},
        {"center_px": [100.0, 100.0], "bbox_px": [50, 100, 100, 1],
         "area_px": 100, "manual_check_status": "待人工确认"}]}}
    _crops = mta.make_table_rule_crops(_fake)
    ok(len(_crops) == 2, "F6 表横线：两条各裁一张")
    ok(all((mta.OUTDIR / "crops" / Path(c["file"]).name).exists() for c in _crops),
       "F6 表横线：裁切文件落盘")
    ok(_crops[0]["manual_check_status"] == "待人工确认"
       and _crops[1]["manual_check_status"] == "待人工确认",
       "F6 表横线：人工确认状态随条目记录")
    ok(_crops[0]["tile"] == "T_r04_c06" and "tablerule_1" in _crops[0]["file"]
       and "tablerule_2" in _crops[1]["file"],
       "F6 表横线：文件名按块+序号")
    # Y9：overlay 缺失的块留一条 missing_overlay 记录，不静默跳过。
    _crops2 = mta.make_table_rule_crops(
        {"T_r04_c09": {"table_rules": [
            {"center_px": [400.0, 300.0], "bbox_px": [100, 300, 600, 1],
             "area_px": 600, "manual_check_status": "待人工确认"}]}})
    ok(len(_crops2) == 1 and _crops2[0].get("missing_overlay") is True
       and _crops2[0].get("file") is None and _crops2[0]["tile"] == "T_r04_c09",
       "Y9 缺 overlay：无 overlay 时留 missing_overlay 记录、不裁图")
    # 低-4：人工确认状态按 (块, 中心 y) 逐条键查，不按块 blanket 标记。
    # 2026-12-13 起确认集合已有 18 个已确认键，空集前提须显式置空再断言。
    _saved_set = mta.TABLE_RULE_MANUAL_CHECKED
    try:
        mta.TABLE_RULE_MANUAL_CHECKED = set()
        ok(mta.table_rule_check_status("T_r04_c09", 2085.0) == "待人工确认",
           "F6 逐条确认：确认集合为空时全部待人工确认")
        mta.TABLE_RULE_MANUAL_CHECKED = {("T_r04_c09", 2085)}
        ok(mta.table_rule_check_status("T_r04_c09", 2085.0)
           == "已人工确认（逐条看图确认）",
           "F6 逐条确认：(块, 中心 y) 在集合内时标已确认")
        ok(mta.table_rule_check_status("T_r04_c10", 2085.0) == "待人工确认",
           "F6 逐条确认：同 y 不同块不 blanket 标记")
    finally:
        mta.TABLE_RULE_MANUAL_CHECKED = _saved_set
    # 2026-12-14：Gimi 输出仅是模型证据，GPT 未逐像素检查原图，不能升级人工真值。
    _want = {("T_r04_c06", y) for y in
             (1384, 1434, 1534, 1584, 1634, 1684, 1734, 1784, 2085, 2135)}
    _want |= {("T_r04_c09", y) for y in (2085, 2135, 2191, 2271)}
    _want |= {("T_r04_c10", y) for y in (2085, 2135, 2191, 2271)}
    ok(mta.TABLE_RULE_MANUAL_CHECKED == set(),
       "F6 复核门禁：GPT 独立视觉复核未完成，确认集合必须为空")
    ok(all(mta.table_rule_check_status(t, float(y)) == "待人工确认"
           for t, y in _want),
       "F6 复核门禁：18 条候选均保持待人工确认")
    _writer = Path(__file__).resolve().parent / "writeback_table_rule_gimi_20261213.py"
    ok("GPT_VISUAL_REVIEW_COMPLETE = False" in _writer.read_text(encoding="utf-8"),
       "F6 复核门禁：旧写回脚本默认阻断")

finally:
    mta.PKG, mta.OUTDIR = _old_pkg, _old_out

print("\n%d PASS, %d FAIL" % (N_PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
