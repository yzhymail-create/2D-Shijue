# -*- coding: utf-8 -*-
"""CG 量测修正 R1–R7 单元测试（2026-12-14，PR #6 审查处置）。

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


def _card(verdict, winner=None, dup=None):
    return {"manual_truth": {"verdict": verdict, "winner_ce": winner,
                             "duplicate_ces": dup},
            "continuation_edges": []}


# ---------- R1：共线性不是决策指标 ----------
out = g.compare_verdict(_card("无法判断"),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.105, 6.0)]))
ok(out["conclusion"] == "一致（代码亦无法区分）", "R1 CG008 型维持无法区分")
ok("三项决策指标" not in " ".join(out["reasons"])
   and "参考量" in " ".join(out["reasons"]), "R1 原因文本不称共线性为决策指标")
out = g.compare_verdict(_card("无法判断"),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.10, 9.0)]))
ok(out["conclusion"].startswith("矛盾"), "R1 切线差超区分阈值可区分")
out = g.compare_verdict(_card("无法判断"),
                        _res([_ce("CE1", 0.10, 5.0), _ce("CE2", 0.12, 5.0)]))
ok(out["conclusion"].startswith("矛盾"), "R1 间距差超 0.01 可区分")

# ---------- R3：合法连接唯一性 ----------
out = g.compare_verdict(_card("合法连接", winner="CE1"),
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
out = g.compare_verdict(_card("合法连接", winner="CE1"),
                        _res([_ce("CE1", 0.1, 5.0), _ce("CE2", None, None)]))
ok(out["conclusion"] == "一致" and "unknown" in " ".join(out["reasons"]),
   "R3 他候选 unknown 时注明唯一性范围")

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

# ---------- R5：字段命名 ----------
src = Path(g.__file__).read_text(encoding="utf-8")
ok("source_ink_radial_clusters_by_radius_px" in src
   and '"radial_clusters_by_radius_px"' not in src,
   "R5 径向簇字段改名源图墨迹")
ok("source_ink_radial_clusters_at_r24px" in src, "R5 flags 字段改名")
out = g.compare_verdict(_card("同一多分支节点"),
                        _res([], clusters24=5))
ok(out["conclusion"] == "一致"
   and "源图墨迹径向簇" in " ".join(out["reasons"]),
   "R5 多分支理由用墨迹簇口径")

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

print("\n%d PASS, %d FAIL" % (N_PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
