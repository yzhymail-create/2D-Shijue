# -*- coding: utf-8 -*-
"""CG 量测修正 R1–R7 单元测试（2026-12-14，PR #6 审查处置；
第二轮复审 PR #8 补 R3 unknown/缺失、R4 同窗口加权、R5 判定隔离、
R6 manifest 完整性、R7 详细日志用例；第三轮复审 2026-12-15 补
P1 唯一可选/集合完整性与 P2 临界 unknown 带用例；第四轮复审
2026-12-15 补焦点墨迹与上游权威全集核对用例）。

只测纯函数与口径：compare_verdict（R1/R2/R3/R5）、coverage_fraction
弧长口径（R4）、verify_frozen_inputs（R6）、字段命名（R5/R7 日志结构
在全量重跑后核对）。不读真实证据卡、不跑 22 组量测。
用法：python3 code/test_gpt_image_analysis_20261213.py（项目根目录运行）
"""
import hashlib
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/home/hatch/workspace/.pylibs")

import numpy as np

import gpt_image_analysis_20261213 as g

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


def _res(ces, dup_tests=None, ink=0.5, clusters24=2):
    return {
        "continuation_edges_measured": ces,
        "duplicate_tests": dup_tests or [],
        "pixel_window": {"focus": [{
            "nearest_ink_units": ink,
            "source_ink_radial_clusters_by_radius_px": {
                "24": [{"panel_angle_deg": 0.0}] * clusters24}}]},
    }


def _ce(cid, dist, tang):
    return {"continuation_id": cid, "recomputed_dist_units": dist,
            "recomputed_arc_tangent_diff_deg": tang}


def _card(verdict, winner=None, dup=None, declared=None, upstream=None):
    # upstream 默认与 declared 一致（上游全集核对通过）；双边漏项等
    # 用例显式传 upstream 构造与 declared 的差异。
    return {"manual_truth": {"verdict": verdict, "winner_ce": winner,
                             "duplicate_ces": dup,
                             "per_ce": {c: "候选" for c in (declared or [])}},
            "continuation_edges": [{"continuation_id": c}
                                   for c in (declared or [])],
            "upstream_continuation_ids": (list(declared or [])
                                          if upstream is None
                                          else list(upstream))}


# ---------- R1/P1/P2：唯一可选才算可区分，临界带 unknown ----------
# CG008 型：两候选均可靠 pass，无唯一可选 -> 代码亦无法区分
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.105, 6.0)]))
ok(out["conclusion"] == "一致（代码亦无法区分）", "R1 CG008 型维持无法区分")
ok("参考量" in " ".join(out["reasons"]), "R1 原因文本称两两差/共线性为参考量")
# 切线差之差超旧参考界也不能选边：两候选均 pass（切线差均 <=15°）
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.10, 9.0)]))
ok(out["conclusion"] == "一致（代码亦无法区分）"
   and not out["flags"]["candidates_distinguishable_by_code"],
   "P1 切线差之差超参考界但双 pass 不可区分")
# 间距差在误差界内/外均不单独决定：CE2 落 unknown 带时不可排除
for _diff in (0.01, 0.02, 0.125, 0.2, 0.25, 0.26):
    out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                            _res([_ce("CE1", 0.10, 5.0),
                                  _ce("CE2", 0.10 + _diff, 5.0)]))
    ok(out["conclusion"] == "一致（代码亦无法区分）"
       and not out["flags"]["candidates_distinguishable_by_code"],
       "P1/P2 间距差 %.3f 时 CE2 未可靠排除不可区分" % _diff)
# 唯一可靠 pass + 其余可靠 fail + 集合完整 -> 矛盾（代码可区分）
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.51, 5.0)]))
ok(out["conclusion"].startswith("矛盾")
   and out["flags"]["candidates_distinguishable_by_code"],
   "P1 唯一 pass 其余 fail 可区分")
# GPT 第三轮反例：三候选 0.60/1.00/1.05、切线差均 25°，最大差 0.45
# 全部不合法，无唯一可选，不得把人工无法判断改成矛盾
out = g.compare_verdict(
    _card("无法判断", declared=["CE1", "CE2", "CE3"]),
    _res([_ce("CE1", 0.60, 25.0), _ce("CE2", 1.00, 25.0),
          _ce("CE3", 1.05, 25.0)]))
ok(out["conclusion"] == "一致（代码亦无法区分）"
   and not out["flags"]["candidates_distinguishable_by_code"]
   and out["flags"]["candidate_separation"]["dist"] == 0.45,
   "P1 GPT 反例三候选全 fail 不判矛盾")
# P1 集合完整性：声明 CE1/CE2 只测到 CE1，差值 0 是缺测不是不可区分
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）"
   and out["flags"]["candidate_set_missing"] == ["CE2"]
   and out["flags"]["candidate_states"]["CE2"] == "missing"
   and not out["flags"]["candidate_set_complete"],
   "P1 无法判断分支查 missing")
# 未声明候选同样使集合不完整，即使量测内已有唯一 pass
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0),
                              _ce("CE9", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）"
   and out["flags"]["candidate_set_unexpected"] == ["CE9"],
   "P1 无法判断分支查 unexpected")
# 完全未声明候选集合：fail-closed，不判一致/矛盾
out = g.compare_verdict(_card("无法判断"),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）",
   "P1 未声明候选集合 fail-closed")
# P2 unknown 带边界：0.125 可靠 pass、(0.125,0.375] unknown、>0.375 fail
for _d, _st in ((0.0, "pass"), (0.125, "pass"), (0.126, "unknown"),
                (0.25, "unknown"), (0.375, "unknown"), (0.376, "fail")):
    ok(g._candidate_state(_ce("CE1", _d, 5.0)) == _st,
       "P2 距离 %.3f 状态 %s" % (_d, _st))
ok(g._candidate_state(_ce("CE1", 0.10, 15.0)) == "pass"
   and g._candidate_state(_ce("CE1", 0.10, 15.1)) == "fail"
   and g._candidate_state(_ce("CE1", None, 5.0)) == "unknown",
   "P2 切线边界与量测缺失状态")
# 合法连接胜者落 unknown 带（0.2/0.3）判无法判断，不判一致也不判矛盾；
# 胜者可靠 fail（0.376）才判矛盾
for _d in (0.2, 0.3, 0.375):
    out = g.compare_verdict(_card("合法连接", winner="CE1",
                                  declared=["CE1", "CE2"]),
                            _res([_ce("CE1", _d, 5.0), _ce("CE2", 1.0, 40.0)]))
    ok(out["conclusion"] == "无法判断（胜者处于临界 unknown 带）",
       "P2 胜者距离 %.3f 临界带判无法判断" % _d)
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.376, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "矛盾", "P2 胜者距离 0.376 可靠 fail 判矛盾")
# 竞争候选落 unknown 带不能被排除
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.30, 5.0)]))
ok(out["conclusion"] == "无法判断（存在未能排除的候选）",
   "P2 竞争候选临界带未能排除")

# ---------- 第四轮 P1：焦点墨迹 + 上游权威全集 ----------
# 唯一 pass/其余 fail 但焦点墨迹超阈值：不能判可区分/矛盾
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)],
                             ink=3.0))
ok(out["conclusion"] == "无法判断（焦点墨迹证据不足）"
   and not out["flags"]["candidates_distinguishable_by_code"],
   "P1 焦点墨迹超阈值不判可区分")
# 焦点墨迹量测缺失同理
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)],
                             ink=None))
ok(out["conclusion"] == "无法判断（焦点墨迹证据不足）"
   and not out["flags"]["candidates_distinguishable_by_code"],
   "P1 焦点墨迹缺失不判可区分")
# 双边同时漏项：card 与 per_ce 都只有 CE1/CE2，上游全集还有 CE3，
# 量测也只有 CE1/CE2 -> 集合不完整，不得判一致/矛盾
out = g.compare_verdict(
    _card("无法判断", declared=["CE1", "CE2"],
          upstream=["CE1", "CE2", "CE3"]),
    _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）"
   and out["flags"]["candidate_set_upstream_missing_from_declared"] == ["CE3"]
   and out["flags"]["candidate_set_missing"] == ["CE3"]
   and not out["flags"]["candidate_set_complete"],
   "P1 双边同时漏项上游核对检出")
# 声明有而上游无的候选同样使集合不完整
out = g.compare_verdict(
    _card("无法判断", declared=["CE1", "CE2", "CE9"],
          upstream=["CE1", "CE2"]),
    _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0),
          _ce("CE9", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）"
   and out["flags"]["candidate_set_declared_not_in_upstream"] == ["CE9"],
   "P1 声明多于上游全集检出")
# 上游全集缺失/为空：fail-closed
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"],
                              upstream=[]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）",
   "P1 上游全集为空 fail-closed")
_card_no_up = _card("无法判断", declared=["CE1", "CE2"])
del _card_no_up["upstream_continuation_ids"]
out = g.compare_verdict(_card_no_up,
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）",
   "P1 无上游全集 fail-closed")
# 合法连接双边漏项：胜者 pass 其余 fail，但上游还有 CE3 未量测
out = g.compare_verdict(
    _card("合法连接", winner="CE1", declared=["CE1", "CE2"],
          upstream=["CE1", "CE2", "CE3"]),
    _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"].startswith("无法判断")
   and out["flags"]["candidate_set_missing"] == ["CE3"],
   "P1 合法连接双边漏项不判一致")
# 上游全集一致时原有判定不受影响（唯一 pass+墨迹 ok 仍判矛盾）
out = g.compare_verdict(_card("无法判断", declared=["CE1", "CE2"],
                              upstream=["CE2", "CE1"]),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"].startswith("矛盾")
   and out["flags"]["candidate_set_complete"],
   "P1 上游全集一致判定不变")

# ---------- R3：合法连接唯一性 ----------
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"] == "一致", "R3 唯一通过判一致")
ok(out["flags"]["candidate_states"] == {"CE1": "pass", "CE2": "fail"},
   "R3 逐候选状态输出")
out = g.compare_verdict(_card("合法连接", winner="CE1"),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 0.2, 10.0)]))
ok(out["conclusion"].startswith("无法判断"), "R3 双候选同过标无法区分")
out = g.compare_verdict(_card("合法连接", winner="CE1"),
                        _res([_ce("CE1", 1.0, 5.0), _ce("CE2", 2.0, 40.0)]))
ok(out["conclusion"] == "矛盾", "R3 胜者不过判矛盾")
# 第二轮复审 P0-R3：unknown 不是 fail，不能排除竞争候选
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", None, None)]))
ok(out["conclusion"] == "无法判断（存在未能排除的候选）",
   "R3 胜者pass+他候选unknown判无法判断")
# 候选缺失（声明了但没进测量表）不得静默删除
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0)]))
ok(out["conclusion"] == "无法判断（存在未能排除的候选）"
   and out["flags"]["candidate_set_missing"] == ["CE2"]
   and out["flags"]["candidate_states"]["CE2"] == "missing",
   "R3 胜者pass+他候选缺失判无法判断")
# 胜者 unknown / 缺失不得判一致
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", None, None), _ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"].startswith("无法判断"), "R3 胜者unknown判无法判断")
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE2", 1.0, 40.0)]))
ok(out["conclusion"].startswith("无法判断"), "R3 胜者缺失判无法判断")
# 胜者 pass + 其余全部 fail + 集合完整 -> 一致（声明集合口径）
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2", "CE3"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0),
                              _ce("CE3", 0.9, 3.0)]))
ok(out["conclusion"] == "一致"
   and out["flags"]["candidate_set_complete"],
   "R3 胜者pass+其余全fail+集合完整判一致")

# GPT 自动复审 R3：candidate_set_complete 同时查 missing 与 unexpected
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0),
                              _ce("CE9", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（存在未声明候选）"
   and out["flags"]["candidate_set_unexpected"] == ["CE9"]
   and not out["flags"]["candidate_set_complete"],
   "R3 未声明候选判无法判断且集合不完整")

# ---------- 第五轮 P1：合法连接 complete 强制 + 墨迹缺失 ----------
# P1-1 反例：声明比上游多 CE3 且 CE3 可靠 fail，complete=False 不得判一致
out = g.compare_verdict(
    _card("合法连接", winner="CE1", declared=["CE1", "CE2", "CE3"],
          upstream=["CE1", "CE2"]),
    _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0),
          _ce("CE3", 1.0, 40.0)]))
ok(out["conclusion"] == "无法判断（候选集合不完整）"
   and not out["flags"]["candidate_set_complete"]
   and out["flags"]["candidate_set_declared_not_in_upstream"] == ["CE3"],
   "P1-1 合法连接声明多于上游不判一致")
# P1-2：合法连接 winner pass + 竞争 fail + ink=None 判无法判断不判矛盾
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0)],
                             ink=None))
ok(out["conclusion"] == "无法判断（焦点墨迹量测缺失）"
   and out["flags"]["focus_nearest_ink_units_min"] is None,
   "P1-2 合法连接墨迹缺失判无法判断")
# 空 focus 同理
_res_empty_focus = _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0)])
_res_empty_focus["pixel_window"]["focus"] = []
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res_empty_focus)
ok(out["conclusion"] == "无法判断（焦点墨迹量测缺失）",
   "P1-2 合法连接空focus判无法判断")
# 实测墨迹超阈值仍判矛盾（缺失与实测无墨迹分开）
out = g.compare_verdict(_card("合法连接", winner="CE1",
                              declared=["CE1", "CE2"]),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", 1.0, 40.0)],
                             ink=3.0))
ok(out["conclusion"] == "矛盾", "P1-2 合法连接墨迹实测超阈值仍判矛盾")

# ---------- R2：重复观测预期关系图 ----------
def _dup(pair, supports, conclusive=True, ratio=0.9):
    return {"ce_pair": list(pair), "supports_duplicate_observation": supports,
            "conclusive": conclusive,
            "overlap_ratio_shorter_covered_tol0p5": ratio,
            "shorter_arc": "GA1", "mean_perp_dist_units_on_overlap": 0.1,
            "direction_diff_deg_on_overlap": 1.0}


# CG011 型：一边 0.712 失败、其余通过 -> 失败边不许传递洗白，降无法判断
tests = [_dup(("CE095", "CE099"), True), _dup(("CE099", "CE103"), True),
         _dup(("CE095", "CE103"), False, ratio=0.712)]
out = g.compare_verdict(_card("重复观测", dup=["CE095", "CE099", "CE103"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"] == "无法判断（预期边失败：CE095–CE103）",
   "R2 CG011 型失败边降级无法判断")
edges = {tuple(e["ce_pair"]): e["state"]
         for e in out["flags"]["duplicate_expected_edges"]}
ok(edges[("CE095", "CE103")] == "失败" and len(edges) == 3,
   "R2 逐边通过/失败输出")
# 任意一对通过但整组不连通 -> 不得一致
tests = [_dup(("CE1", "CE2"), True), _dup(("CE1", "CE3"), False),
         _dup(("CE2", "CE3"), False)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2", "CE3"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"].startswith("无法判断（预期边失败"),
   "R2 any() 过宽已修：失败边降级无法判断")
# 缺边（无共享弧）-> 无结论
tests = [_dup(("CE1", "CE2"), True)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2", "CE3"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"].startswith("无法判断"), "R2 缺边判无法判断")
# 无结论边
tests = [_dup(("CE1", "CE2"), False, conclusive=False)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"].startswith("无法判断"), "R2 无结论边判无法判断")
# 无结论边不许靠传递洗白：两边通过、一边无结论 -> 无法判断
tests = [_dup(("CE1", "CE2"), True), _dup(("CE2", "CE3"), True),
         _dup(("CE1", "CE3"), False, conclusive=False)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2", "CE3"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"] == "无法判断（预期边无结论：CE1–CE3）",
   "R2 无结论边不许传递洗白")
# 三节点全部预期边通过 -> 一致
tests = [_dup(("CE1", "CE2"), True), _dup(("CE2", "CE3"), True),
         _dup(("CE1", "CE3"), True)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2", "CE3"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"] == "一致", "R2 全部预期边通过判一致")
# 两节点通过
tests = [_dup(("CE1", "CE2"), True)]
out = g.compare_verdict(_card("重复观测", dup=["CE1", "CE2"]),
                        _res([], dup_tests=tests))
ok(out["conclusion"] == "一致", "R2 两节点通过判一致")

# ---------- R4：覆盖率弧长口径 ----------
long_pl = np.array([[0.0, 0.0], [100.0, 0.0]])
# 非均匀采样：密集点在覆盖段、稀疏点在未覆盖段，点数口径会虚高
short = np.vstack([np.column_stack([np.linspace(0, 10, 101),
                                    np.zeros(101)]),
                   np.array([[50.0, 5.0], [100.0, 5.0]])])
frac, n, length = g.coverage_fraction(short, long_pl, 0.5)
# 弧长：覆盖段约 10 + 斜段小部分；总长约 10+~50.2+50=110，覆盖率应 <0.2
ok(frac is not None and frac < 0.2, "R4 非均匀采样按弧长计（frac=%.3f）" % frac)
ok(abs(length - 100.31) < 0.1, "R4 窗口弧长正确（%.2f）" % length)
# 进出窗口：折线离开窗口再进入，不得跨连
pl = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 100.0], [20.0, 100.0],
               [20.0, 0.0], [30.0, 0.0]])
win = (-5.0, -5.0, 35.0, 5.0)
frags = g.clip_polyline_to_window(pl, win)
ok(len(frags) == 2, "R4 进出窗口断成两片段（%d）" % len(frags))
frac, n, length = g.coverage_fraction(pl, np.array([[0.0, 0.0], [30.0, 0.0]]),
                                      0.5, window=win)
# 窗口内弧长 = 10+5 + 5+10 = 30，其中贴 y=0 的 20 单位全覆盖，
# 竖段 5+5 中仅近 y=0 的 0.5×2 覆盖 -> 约 21/30=0.70
ok(abs(length - 30.0) < 0.1 and abs(frac - 0.70) < 0.03,
   "R4 窗口裁剪弧长与覆盖率（len=%.2f frac=%.3f）" % (length, frac))
# 完全在窗口外
frac, n, length = g.coverage_fraction(np.array([[100.0, 100.0], [110.0, 100.0]]),
                                      long_pl, 0.5, window=win)
ok(frac is None and length == 0.0, "R4 窗口外无弧长返回 None")

# 长弧窗口外绕回不得提供覆盖证据（同窗口裁剪）
short_in = np.array([[0.0, 0.0], [10.0, 0.0]])
long_outside = np.array([[0.0, 100.0], [10.0, 100.0], [10.0, 0.0],
                         [0.0, 0.0]])
# 长弧在窗口 y<=5 内只有 x=10 竖段尾巴与 y=0 段？构造：窗口只含 y in [-5,5]，
# 长弧 y=0 段在窗口内会覆盖；改窗口 x 上限使 y=0 段大部分在外：
win2 = (-5.0, -5.0, 5.0, 5.0)
frac, n, length = g.coverage_fraction(short_in, long_outside, 0.5, window=win2)
# 短弧窗口内长 5（x 0..5）；长弧窗口内片段：x=10 竖段不在窗口，y=0 段 x 5..0
# 与短弧重合 -> 覆盖率应为 1（共同窗口内确实重合）
ok(abs(length - 5.0) < 1e-9 and abs(frac - 1.0) < 0.02,
   "R4 同窗口内重合覆盖率1（len=%.2f frac=%.3f）" % (length, frac))
# 长弧只在窗口外与短弧接近：窗口内无长弧 -> 覆盖率 0
long_far = np.array([[0.0, 0.2], [10.0, 0.2]])
win3 = (-5.0, -5.0, 15.0, -0.9)  # 短弧 y=-1 在窗口内，长弧 y=-0.8 在窗口外但距短弧 0.2<tol
frac, n, length = g.coverage_fraction(np.array([[0.0, -1.0], [10.0, -1.0]]),
                                      np.array([[0.0, -0.8], [10.0, -0.8]]),
                                      0.5, window=win3)
ok(frac == 0.0, "R4 长弧窗口外不提供覆盖（frac=%.3f）" % frac)
# 极短片段按真实弧长加权：覆盖段 10 单位 + 未覆盖短段 0.01 单位
short_mix = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 0.01]])
# 第二段竖直 0.01，距长弧 <=0.01 仍在 tol 内，改走远处短段：
short_mix = np.vstack([np.array([[0.0, 0.0], [10.0, 0.0]]),
                       np.array([[10.0, 5.0], [10.01, 5.0]])])
frac, n, length = g.coverage_fraction(short_mix, long_pl, 0.5)
# 总长约 10+5+0.01，覆盖约 10+0.5 -> 约 0.70；短段权重仅 0.01 不虚增
ok(abs(length - 15.01) < 0.01 and abs(frac - 10.5 / 15.01) < 0.02,
   "R4 区间弧长加权（len=%.3f frac=%.3f）" % (length, frac))
pts_w, w_w, tot_w = g.weighted_interval_samples(
    [np.array([[0.0, 0.0], [0.03, 0.0]]), np.array([[0.0, 1.0], [10.0, 1.0]])])
ok(abs(w_w.sum() - tot_w) < 1e-9 and abs(tot_w - 10.03) < 1e-9,
   "R4 权重和严格等于总弧长")
# 边界恰好相切：短弧贴窗口边界 y=5，长弧同线
frac, n, length = g.coverage_fraction(
    np.array([[0.0, 5.0], [10.0, 5.0]]),
    np.array([[0.0, 5.0], [10.0, 5.0]]), 0.5, window=(-5.0, -5.0, 15.0, 5.0))
ok(abs(frac - 1.0) < 1e-9 and abs(length - 10.0) < 1e-9,
   "R4 边界相切不丢弧长")

# ---------- R5：字段命名与判定隔离 ----------
src = Path(g.__file__).read_text(encoding="utf-8")
ok("source_ink_radial_clusters_by_radius_px" in src
   and '"radial_clusters_by_radius_px"' not in src,
   "R5 径向簇字段改名源图墨迹")
ok("source_ink_radial_clusters_at_r24px" in src, "R5 flags 字段改名")
# 第二轮复审 P0-R5：簇数不得参与判定，改变非导线墨迹不改变结论
conclusions = set()
for clusters in (0, 1, 2, 3, 5, 9):
    for ink in (0.0, 5.0):
        out = g.compare_verdict(_card("同一多分支节点"),
                                _res([], clusters24=clusters, ink=ink))
        conclusions.add(out["conclusion"])
ok(conclusions == {"无法判断（缺少独立导线拓扑证据）"},
   "R5 墨迹簇数/焦点墨迹变化不改变多分支结论")
out = g.compare_verdict(_card("同一多分支节点"), _res([], clusters24=5))
ok("只作样本观察" in " ".join(out["reasons"])
   and "不参与判定" in " ".join(out["reasons"]),
   "R5 理由声明墨迹簇仅观察量")

# ---------- R6：冻结 manifest 门禁 ----------
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    (root / "a.txt").write_bytes(b"hello")
    exp = {"a.txt": {"bytes": 5,
                     "sha256": hashlib.sha256(b"hello").hexdigest()}}
    ok(g.verify_frozen_inputs(exp, root, ["a.txt"]) == [],
       "R6 哈希一致通过")
    (root / "a.txt").write_bytes(b"hellx")
    probs = g.verify_frozen_inputs(exp, root, ["a.txt"])
    ok(probs and probs[0]["class"] == "哈希不符", "R6 篡改同字节哈希不符须失败")
    (root / "a.txt").write_bytes(b"hello!")
    probs = g.verify_frozen_inputs(exp, root, ["a.txt"])
    ok(probs and probs[0]["class"] == "字节不符", "R6 字节不符分类")
    probs = g.verify_frozen_inputs(exp, root, ["b.txt"])
    ok(probs and probs[0]["class"] == "未登记", "R6 未登记分类")
    exp["b.txt"] = {"bytes": 1, "sha256": "0" * 64}
    probs = g.verify_frozen_inputs(exp, root, ["b.txt"])
    ok(probs and probs[0]["class"] == "输入缺失", "R6 缺文件分类")

# ---------- R6 补强：manifest 必需路径完整性 ----------
import json as _json
groups = ["CG001", "CG002"]
files = {"qa/stitch_pilot/stitch_result_65tiles.json":
         {"bytes": 1, "sha256": "a" * 64}}
for gid in groups:
    for rel in g.group_input_relpaths(gid):
        files[rel] = {"bytes": 2, "sha256": "b" * 64}
files["qa/tiles/T1/T1_full_8px.png"] = {"bytes": 3, "sha256": "c" * 64}
ok(g.validate_input_manifest(files, groups,
                             ["qa/tiles/T1/T1_full_8px.png"]) == [],
   "R6 manifest完整通过")
bad = dict(files); del bad["qa/stitch_pilot/stitch_result_65tiles.json"]
probs = g.validate_input_manifest(bad, groups, ["qa/tiles/T1/T1_full_8px.png"])
ok(any(p["class"] == "manifest缺必需项" for p in probs),
   "R6 manifest缺stitch必需项")
bad = dict(files); del bad[g.group_input_relpaths("CG002")[0]]
probs = g.validate_input_manifest(bad, groups, ["qa/tiles/T1/T1_full_8px.png"])
ok(any(p["class"] == "manifest缺必需项" for p in probs),
   "R6 manifest缺某组输入项")
bad = dict(files); bad["qa/extra.txt"] = {"bytes": 1, "sha256": "d" * 64}
probs = g.validate_input_manifest(bad, groups, ["qa/tiles/T1/T1_full_8px.png"])
ok(any(p["class"] == "manifest多余项" for p in probs),
   "R6 manifest多余条目")
bad = dict(files); bad["qa/stitch_pilot/stitch_result_65tiles.json"] = {"bytes": 1}
probs = g.validate_input_manifest(bad, groups, ["qa/tiles/T1/T1_full_8px.png"])
ok(any(p["class"] == "manifest字段缺失" for p in probs),
   "R6 manifest字段缺失")
bad = dict(files)
bad["qa/stitch_pilot/stitch_result_65tiles.json"] = {"bytes": "x",
                                                     "sha256": "zz"}
probs = g.validate_input_manifest(bad, groups, ["qa/tiles/T1/T1_full_8px.png"])
ok(sum(p["class"] == "manifest字段错误" for p in probs) == 2,
   "R6 manifest字段类型错误")
man, probs = g.parse_input_manifest_text(
    '{"files": {"a": {"bytes": 1, "sha256": "' + "a" * 64 + '"},'
    ' "a": {"bytes": 2, "sha256": "' + "b" * 64 + '"}}}')
ok(any(p["class"] == "manifest重复键" for p in probs),
   "R6 manifest重复键检出")
man, probs = g.parse_input_manifest_text("{not json")
ok(man is None and probs[0]["class"] == "manifest损坏",
   "R6 manifest损坏检出")
man, probs = g.parse_input_manifest_text('{"note": "no files"}')
ok(man is None and probs, "R6 manifest缺files检出")

# ---------- R7：逐组详细日志 ----------
res_log = {
    "group": "CG011", "status": "完成", "fail_class": None,
    "fail_reason": None, "notes": ["示例note"],
    "overlay_path": "overlays/CG011_overlay.png",
    "continuation_edges_measured": [_ce("CE095", 0.0, 0.0)],
    "duplicate_tests": [_dup(("CE095", "CE103"), False, ratio=0.711)],
    "verdict_comparison": {
        "conclusion": "无法判断（预期边失败：CE095–CE103）",
        "reasons": ["失败边未通过"],
        "flags": {"candidate_states": {"CE095": "pass"},
                  "duplicate_expected_edges": [
                      {"ce_pair": ["CE095", "CE103"], "state": "失败",
                       "overlap_ratio": 0.711}]}}}
log_text = "\n".join(g.format_group_log_lines(res_log))
for needle in ("候选量测 1 条", "CE095", "state=pass", "重复观测预期边",
               "重复检验", "conclusion=无法判断", "原因：失败边未通过",
               "fail_class=None", "fail_reason=None", "notes：示例note",
               "overlay=overlays/CG011_overlay.png"):
    ok(needle in log_text, "R7 日志含 %s" % needle)

print("\n%d PASS, %d FAIL" % (N_PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
