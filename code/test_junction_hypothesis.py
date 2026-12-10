# -*- coding: utf-8 -*-
"""junction_hypothesis 合成测试（GPT 第十三轮 §4 第二步，任务 A 设计阶段）。

覆盖 6 类用例（全部合成几何数据，不依赖生产数据、不读生产 JSON）：
1. 一弧端点与两弧同点成合法 T/Y 分支 -> 同一 junction；
2. 同一弧端点被错误投影到两个不同位置 -> 冲突 / 拒识；
3. 同一物理接续多 tile 重复报告 -> 只留一个 canonical relation、其余 supporting；
4. 一弧内部同一位置多个真实分支 -> 允许共享 junction；
5. 同一弧内部相距大于容差的独立接入点 -> 不得错误合并
   （含弧折回：图上点几乎重合、弧长位置远离）；
6. 候选证据缺失、输入顺序 / tile 顺序变化 -> 状态与 ID 可复现
   （另附：CE 两侧分裂审计、与现行生产裁决的对照）。

坐标单位：point_drawing 用图纸单位，arc_length_pos_px 用 px，
容差默认 pos_tol_units=2.0 单位、arc_pos_tol_px=16.0 px（沿用现行
试点值，本测试不标定、不改值）。

运行：~/workspace/.py312/python/bin/python3.12 code/test_junction_hypothesis.py
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。）
"""
import copy
import itertools
import json
import os
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import junction_hypothesis as jh

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def mk_ce(cid, ga, end_a, pos_a, pt_a, gb, end_b, pos_b, pt_b,
          dist=0.1, tang_bx=0.0, tang_arc=0.0,
          bx_a=None, bx_b=None, tile_a="T_r01_c01", tile_b="T_r01_c02"):
    """生产 CE 同形合成边。pt 为 [x, y] 图纸单位坐标或 None（缺证据）。"""
    return {"continuation_id": cid, "status": "probable",
            "status_reason": "synthetic", "kind": "through_arc",
            "dist_units": dist,
            "bx_tangent_diff_deg": tang_bx,
            "arc_tangent_diff_deg": tang_arc,
            "bx_a": bx_a or ("BX_" + cid + "_a"),
            "bx_b": bx_b or ("BX_" + cid + "_b"),
            "tile_a": tile_a, "tile_b": tile_b,
            "global_arc_a": ga, "global_arc_b": gb,
            "attachment_a_global": {"valid": True, "end": end_a,
                                    "arc_length_pos_px": pos_a,
                                    "point_drawing": pt_a},
            "attachment_b_global": {"valid": True, "end": end_b,
                                    "arc_length_pos_px": pos_b,
                                    "point_drawing": pt_b}}


# ---------- 用例 1：端点 T/Y 合法多分支 ----------
ces1 = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
              "GA2", "a", 0.0, [100.0, 100.0]),
        mk_ce("CE02", "GA1", "b", 800.0, [100.0, 100.0],
              "GA3", "a", 0.0, [100.0, 100.0])]
r1 = jh.analyze_junctions(ces1)
check("1a T 分支：1 个 junction、度数 3",
      len(r1["junctions"]) == 1 and r1["junctions"][0]["degree"] == 3)
check("1b T 分支：verdict legal_multi_branch、两 CE 同组",
      r1["junctions"][0]["verdict"] == "legal_multi_branch"
      and r1["junctions"][0]["continuation_ids"] == ["CE01", "CE02"])
check("1c T 分支：无弧端独占冲突、无分裂",
      r1["arc_end_conflicts"] == [] and r1["split_continuations"] == [])
# Y 分支（四弧同点，度数 4）
ces1y = ces1 + [mk_ce("CE03", "GA1", "b", 800.0, [100.0, 100.0],
                      "GA4", "a", 0.0, [100.0, 100.0])]
r1y = jh.analyze_junctions(ces1y)
check("1d Y 分支（四弧同点）：1 个 junction、度数 4、合法多分支",
      len(r1y["junctions"]) == 1 and r1y["junctions"][0]["degree"] == 4
      and r1y["junctions"][0]["verdict"] == "legal_multi_branch")
# 对照：现行生产裁决会把用例 1 全降 candidate（P0 问题的复现）
import stitch_pilot as sp
es1_prod = copy.deepcopy(ces1)
cg1 = sp.adjudicate_continuation_conflicts(es1_prod)
check("1e 对照：现行 adjudicate 把合法 T 分支判 1 冲突组、全降 candidate"
      "（P0 误杀复现，本模块应改判）",
      len(cg1) == 1 and all(e["status"] == "candidate" for e in es1_prod))

# ---------- 用例 2：同一弧端点错误投影到两个不同位置 ----------
ces2 = [mk_ce("CE11", "GA1", "b", 800.0, [100.0, 100.0],
              "GA2", "a", 0.0, [100.0, 100.0]),
        mk_ce("CE12", "GA1", "b", 800.0, [105.0, 100.0],
              "GA3", "a", 0.0, [105.0, 100.0])]
r2 = jh.analyze_junctions(ces2)
check("2a 错误投影：2 个 junction（5 单位分离 > 2.0 容差）",
      len(r2["junctions"]) == 2)
check("2b 错误投影：弧端独占冲突 1 条，GA1/b、间距 5.0 单位",
      len(r2["arc_end_conflicts"]) == 1
      and r2["arc_end_conflicts"][0]["global_arc_id"] == "GA1"
      and r2["arc_end_conflicts"][0]["end"] == "b"
      and r2["arc_end_conflicts"][0]["separation_units"] == 5.0
      and set(r2["arc_end_conflicts"][0]["continuation_ids"])
      == {"CE11", "CE12"})
check("2c 错误投影：两组均 mutual_conflict、无一判合法多分支",
      all(j["verdict"] == "mutual_conflict" for j in r2["junctions"])
      and r2["summary"]["n_legal_multi_branch"] == 0)

# ---------- 用例 3：同一物理接续多 tile 重复报告 ----------
ces3 = [mk_ce("CE21", "GA1", "b", 800.0, [100.0, 100.0],
              "GA2", "a", 0.0, [100.0, 100.0], dist=0.10,
              tile_a="T_r01_c01", tile_b="T_r01_c02"),
        mk_ce("CE22", "GA1", "b", 800.0, [100.3, 100.2],
              "GA2", "a", 0.0, [99.8, 100.1], dist=0.05,
              tile_a="T_r02_c01", tile_b="T_r02_c02")]
r3 = jh.analyze_junctions(ces3)
check("3a 重复观测：1 个 junction、度数 2",
      len(r3["junctions"]) == 1 and r3["junctions"][0]["degree"] == 2)
check("3b 重复观测：verdict duplicate_observation",
      r3["junctions"][0]["verdict"] == "duplicate_observation")
rel3 = r3["junctions"][0]["relations"]
check("3c 重复观测：只留 1 个 relation，canonical 为距离更小的 CE22、"
      "CE21 为 supporting",
      len(rel3) == 1 and rel3[0]["canonical_id"] == "CE22"
      and rel3[0]["supporting_ids"] == ["CE21"]
      and rel3[0]["relation_key"] == "GA1|GA2")
# canonical 选择：证据完整者优先于距离更小但切线缺失者
ces3b = [mk_ce("CE21", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0], dist=0.01,
               tang_bx=None, tang_arc=None),
         mk_ce("CE22", "GA1", "b", 800.0, [100.3, 100.2],
               "GA2", "a", 0.0, [99.8, 100.1], dist=0.05)]
r3b = jh.analyze_junctions(ces3b)
check("3d canonical 选择：切线证据完整者优先（CE22 距离大仍为 canonical）",
      r3b["junctions"][0]["relations"][0]["canonical_id"] == "CE22")

# ---------- 用例 4：一弧内部同一位置多个真实分支 ----------
ces4 = [mk_ce("CE31", "GA1", "interior", 400.0, [200.0, 200.0],
              "GA2", "a", 0.0, [200.0, 200.0]),
        mk_ce("CE32", "GA1", "interior", 400.0, [200.0, 200.0],
              "GA3", "a", 0.0, [200.0, 200.0])]
r4 = jh.analyze_junctions(ces4)
check("4a 内部多分支：1 个 junction、度数 3、合法多分支",
      len(r4["junctions"]) == 1 and r4["junctions"][0]["degree"] == 3
      and r4["junctions"][0]["verdict"] == "legal_multi_branch")
# 弧长位置在容差内（400/405px）仍属同一附着
ces4b = [mk_ce("CE31", "GA1", "interior", 400.0, [200.0, 200.0],
               "GA2", "a", 0.0, [200.0, 200.0]),
         mk_ce("CE32", "GA1", "interior", 405.0, [200.0, 200.0],
               "GA3", "a", 0.0, [200.0, 200.0])]
r4b = jh.analyze_junctions(ces4b)
check("4b 内部多分支（弧长 400/405px 在容差内）：仍同一 junction、"
      "合法多分支",
      len(r4b["junctions"]) == 1
      and r4b["junctions"][0]["verdict"] == "legal_multi_branch")

# ---------- 用例 5：同弧内部相距大于容差的独立接入点 ----------
ces5 = [mk_ce("CE41", "GA1", "interior", 100.0, [50.0, 50.0],
              "GA2", "a", 0.0, [50.0, 50.0]),
        mk_ce("CE42", "GA1", "interior", 400.0, [350.0, 50.0],
              "GA3", "a", 0.0, [350.0, 50.0])]
r5 = jh.analyze_junctions(ces5)
check("5a 独立接入点（弧长 100/400px、图上 300 单位）：2 个 junction、"
      "各 single_connection、无冲突",
      len(r5["junctions"]) == 2
      and all(j["verdict"] == "single_connection" for j in r5["junctions"])
      and r5["arc_end_conflicts"] == [])
# 5b 弧折回：两点图上仅 0.5 单位（< 容差），弧长差 300px（> 容差）
ces5b = [mk_ce("CE41", "GA1", "interior", 100.0, [50.0, 50.0],
               "GA2", "a", 0.0, [50.0, 50.0]),
         mk_ce("CE42", "GA1", "interior", 400.0, [50.5, 50.0],
               "GA3", "a", 0.0, [50.5, 50.0])]
r5b = jh.analyze_junctions(ces5b)
check("5b 弧折回（图上 0.5 单位、弧长差 300px）：仍 2 个 junction、"
      "不得错误合并",
      len(r5b["junctions"]) == 2
      and all(j["verdict"] == "single_connection" for j in r5b["junctions"])
      and r5b["split_continuations"] == [])

# ---------- 用例 6：证据缺失、输入顺序 / tile 顺序可复现 ----------
# 6a 输入顺序：3 种排列输出 JSON 全同（含 junction id）
base6 = ces1 + ces4 + ces3[:1]
outs6 = []
for perm in (base6, list(reversed(base6)),
             [base6[2], base6[0], base6[4], base6[1], base6[3]]):
    outs6.append(jh.analyze_junctions_json(perm))
check("6a 输入顺序变化（3 种排列）：输出 JSON 全同、ID 可复现",
      outs6[0] == outs6[1] == outs6[2])
# 6b tile 顺序：同一批 CE 以不同 tile 标注顺序输入，输出全同
ces6b1 = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
                "GA2", "a", 0.0, [100.0, 100.0],
                tile_a="T_r01_c01", tile_b="T_r01_c02"),
          mk_ce("CE02", "GA1", "b", 800.0, [100.0, 100.0],
                "GA3", "a", 0.0, [100.0, 100.0],
                tile_a="T_r02_c01", tile_b="T_r02_c02")]
ces6b2 = [dict(ces6b1[1]), dict(ces6b1[0])]
check("6b tile/输入顺序变化：T 分支判定与 ID 全同",
      jh.analyze_junctions_json(ces6b1)
      == jh.analyze_junctions_json(ces6b2))
# 6c 缺附着点：CE02 b 侧无 point_drawing -> 该 claim 无法定位，
# 自成无点组判 undecidable；CE02 两侧分裂；主组不判合法多分支
ces6c = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0]),
         mk_ce("CE02", "GA1", "b", 800.0, [100.0, 100.0],
               "GA3", "a", 0.0, None)]
r6c = jh.analyze_junctions(ces6c)
check("6c 缺附着点：无点组判 undecidable、missing_evidence 指明 CE02 b 侧、"
      "CE02 两侧分裂、无合法多分支",
      len(r6c["junctions"]) == 2
      and any(j["verdict"] == "undecidable"
              and any("CE02" in m and "b" in m
                      for m in j["missing_evidence"])
              for j in r6c["junctions"])
      and r6c["split_continuations"] == ["CE02"]
      and r6c["summary"]["n_legal_multi_branch"] == 0)
# 6d 仅缺切线：不判 undecidable（切线是方向证据，不决定位置分组）
ces6d = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0],
               tang_bx=None, tang_arc=None),
         mk_ce("CE02", "GA1", "b", 800.0, [100.0, 100.0],
               "GA3", "a", 0.0, [100.0, 100.0])]
r6d = jh.analyze_junctions(ces6d)
check("6d 仅缺切线：仍判 legal_multi_branch、缺失记入 notes 不改 verdict",
      r6d["junctions"][0]["verdict"] == "legal_multi_branch"
      and any("切线" in n for n in r6d["junctions"][0]["notes"]))
# 6e CE 两侧分裂：两侧附着点相距 10 单位 -> 记入 split_continuations
ces6e = [mk_ce("CE51", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [110.0, 100.0])]
r6e = jh.analyze_junctions(ces6e)
check("6e CE 两侧分裂（10 单位）：2 个 junction、split_continuations 含 CE51",
      len(r6e["junctions"]) == 2
      and r6e["split_continuations"] == ["CE51"])
# 6f invalid 附着不崩：valid=False 的一侧不建声明
ces6f = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0])]
ces6f[0]["attachment_b_global"] = {"valid": False, "end": None,
                                   "arc_length_pos_px": None,
                                   "point_drawing": None,
                                   "fail_reason": "投影失败"}
r6f = jh.analyze_junctions(ces6f)
check("6f invalid 附着：不崩、缺失证据记入 undecidable",
      len(r6f["junctions"]) == 1
      and r6f["junctions"][0]["verdict"] == "undecidable"
      and any("投影失败" in m
              for m in r6f["junctions"][0]["missing_evidence"]))

# ---------- 用例 7：分裂 CE 排除出度数/关系计数（冷读 A-🟡1，2026-12-10）----------
# 7a 冷读复现：CE01 正常 + CE02 两侧相距 10 单位（分裂）-> JH001 不得
# 判 legal_multi_branch（旧实现：度数 3、reason 写“对侧附着均落在同一
# 交汇点”）；修后 JH001 为 single_connection（度数 2），JH002 为
# undecidable（组内 CE 全部分裂）。
ces7a = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0]),
         mk_ce("CE02", "GA3", "a", 0.0, [100.0, 100.0],
               "GA4", "a", 0.0, [110.0, 100.0], dist=10.0)]
r7a = jh.analyze_junctions(ces7a)
check("7a 分裂 CE 不撑度数：JH001 度数 2、single_connection，"
      "JH002 undecidable（全分裂）、无合法多分支",
      len(r7a["junctions"]) == 2
      and r7a["junctions"][0]["degree"] == 2
      and r7a["junctions"][0]["verdict"] == "single_connection"
      and r7a["junctions"][1]["verdict"] == "undecidable"
      and r7a["summary"]["n_legal_multi_branch"] == 0
      and r7a["split_continuations"] == ["CE02"])
check("7a 分裂 CE 排除字段：JH001 excluded 含 CE02、relations 不含 CE02",
      r7a["junctions"][0]["excluded_split_continuation_ids"] == ["CE02"]
      and all("CE02" not in rel["continuation_ids"]
              for rel in r7a["junctions"][0]["relations"]))
# 7b 分裂 CE 不得当 canonical：CE21 正常、CE22 同弧对但两侧分裂 ->
# JH001 只按 CE21 计，canonical 为 CE21，CE22 不进 relations。注：
# CE22 的分裂同时使 GA2/a 落在两个位置，规则 2a/2b 另判 mutual_conflict
#（冲突优先，安全）；本项只断言 relations/canonical 已排除分裂 CE。
ces7b = [mk_ce("CE21", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0], dist=0.10),
         mk_ce("CE22", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [110.0, 100.0], dist=10.0)]
r7b = jh.analyze_junctions(ces7b)
check("7b 分裂 CE 不当 canonical：JH001 relations 仅 CE21、canonical 为 CE21、"
      "CE22 在 excluded（verdict 另由 2a/2b 判 mutual_conflict）",
      len(r7b["junctions"]) == 2
      and len(r7b["junctions"][0]["relations"]) == 1
      and r7b["junctions"][0]["relations"][0]["canonical_id"] == "CE21"
      and r7b["junctions"][0]["relations"][0]["continuation_ids"] == ["CE21"]
      and r7b["junctions"][0]["excluded_split_continuation_ids"] == ["CE22"]
      and r7b["junctions"][0]["verdict"] == "mutual_conflict")
# 7c 真 3 弧分支 + 一条分裂 CE：度数仍为 3（不是 4），仍判合法多分支，
# reason 须明说分裂 CE 已排除（不得与 notes 矛盾）。
ces7c = [mk_ce("CE01", "GA1", "b", 800.0, [100.0, 100.0],
               "GA2", "a", 0.0, [100.0, 100.0]),
         mk_ce("CE02", "GA1", "b", 800.0, [100.0, 100.0],
               "GA3", "a", 0.0, [100.0, 100.0]),
         mk_ce("CE03", "GA4", "a", 0.0, [100.0, 100.0],
               "GA5", "a", 0.0, [110.0, 100.0], dist=10.0)]
r7c = jh.analyze_junctions(ces7c)
check("7c 真分支+分裂 CE：JH001 度数 3（非 4）、legal_multi_branch、"
      "reason 写明分裂 CE 已排除",
      len(r7c["junctions"]) == 2
      and r7c["junctions"][0]["degree"] == 3
      and r7c["junctions"][0]["verdict"] == "legal_multi_branch"
      and "已排除出度数/关系计数" in r7c["junctions"][0]["reason"]
      and r7c["junctions"][0]["excluded_split_continuation_ids"] == ["CE03"])

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
for n in fails:
    print("FAILED: " + n)
sys.exit(1 if fails else 0)
