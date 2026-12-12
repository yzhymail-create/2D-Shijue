# -*- coding: utf-8 -*-
"""证据卡字段口径测试（GPT 第十四轮补充核验 §2，2026-12-12）。

测 `make_conflict_evidence_cards.normalize_evidence_fields` 与
`assert_evidence_consistency`：必需缺失与说明性缺失分类、详情与
ranking 一致性断言。

根因（CG006 CE055/CE058 被抽查到，全量 22 组 49 条 CE 中 45 条
through_arc 全部如此）：旧 `merged_missing_fields` 把 ranking 只算
切线缺失的必需项、与卡片补算的 bx_b/supporting/重叠关系说明项塞进
同一个 `missing_fields`，而 `evidence_completeness` 照抄 ranking，
于是出现 complete + missing 非空、ranking 缺失却为空的矛盾。

口径（v2）：
- required（必需缺失）：只含切线缺失，与 ranking 同源；卡片不得新增
  必需项（非 through_arc 的 bx_b 缺失除外，是防御性真缺失）。
- informational（说明性缺失）：through_arc 的 bx_b 缺失、supporting
  为空、无重叠关系；不降低完整度。
- completeness：必需缺失为空 complete；两项切线都缺 missing；其余 partial。
  绝不出现 complete + 必需缺失非空。

另含全量真实数据回归：读 v1 全部 22 组 JSON，逐 CE 断言规范化后的
必需缺失 == ranking 缺失、完整度 == ranking 完整度（CG006 式矛盾
在真实数据上归零）；以及生成器自查同款断言（v2 JSON 的 missing_fields
与 ranking 一致）。

运行：~/workspace/.py312/python/bin/python3.12 code/test_evidence_card_fields.py
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。）
"""
import json
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

import make_conflict_evidence_cards as mcec

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


BX_B_NOTE = "bx_b缺失（through_arc：对侧无重合BX，只有虚拟投影点）"
SUP_NOTE = "supporting为空（无其他BX对同物理接续的重复观测）"
REL_NOTE = "arc_overlap_relations中无本CE的曲线重叠关系"


def ce(kind="through_arc", bx_b=None, supporting=None, bx_tan=18.5,
       arc_tan=18.4):
    return {"kind": kind, "bx_b": bx_b, "supporting": supporting,
            "bx_tangent_diff_deg": bx_tan, "arc_tangent_diff_deg": arc_tan}


def audit(bx_b=None, supporting_sources=None):
    return {"bx_b": bx_b, "supporting_sources": supporting_sources or []}


# --- 1. CG006 形状：through_arc、bx_b 缺失、supporting 有 1 条、有重叠关系 ---
n = mcec.normalize_evidence_fields(
    ce(supporting=[{"bx_a": "X"}]), audit(), [], {"CE055": [{}]}, "CE055")
check("1a through_arc bx_b 缺失是说明项、不是必需项",
      n["required"] == [] and n["informational"] == [BX_B_NOTE])
check("1b 只有说明项时完整度仍是 complete",
      n["completeness"] == "complete")
mcec.assert_evidence_consistency(
    "CE055", n, {"missing_fields": [], "evidence_completeness": "complete"})
check("1c CG006 形状：详情与 ranking 一致、不断言", True)

# --- 2. 三项说明全有：bx_b 缺失 + supporting 为空 + 无重叠关系 ---
n = mcec.normalize_evidence_fields(ce(), audit(), [], {}, "CE003")
check("2a 三项说明全进 informational、不进 required",
      n["required"] == []
      and n["informational"] == sorted([BX_B_NOTE, SUP_NOTE, REL_NOTE]))
check("2b 三项说明全有时完整度仍是 complete",
      n["completeness"] == "complete")

# --- 3. coincident_bx 形状（CE095）：bx_b 存在、supporting 有、重叠关系有 ---
n = mcec.normalize_evidence_fields(
    ce(kind="coincident_bx", bx_b="T:BX-001", supporting=[{"bx_a": "X"}]),
    audit(bx_b="T:BX-001", supporting_sources=[{"bx_a": "X"}]),
    [], {"CE095": [{}]}, "CE095")
check("3a coincident_bx 无缺失：两类缺失都为空、complete",
      n["required"] == [] and n["informational"] == []
      and n["completeness"] == "complete")

# --- 4. 切线缺失是必需项，决定完整度 ---
n = mcec.normalize_evidence_fields(
    ce(bx_tan=None), audit(), ["bx_tangent_diff_deg"], {"CE": [{}]}, "CE")
check("4a 缺一项切线：required 有该项、完整度 partial",
      n["required"] == ["bx_tangent_diff_deg缺失"]
      and n["completeness"] == "partial")
n = mcec.normalize_evidence_fields(
    ce(bx_tan=None, arc_tan=None), audit(),
    ["bx_tangent_diff_deg", "arc_tangent_diff_deg"], {"CE": [{}]}, "CE")
check("4b 缺两项切线：required 有两项、完整度 missing",
      n["required"] == ["arc_tangent_diff_deg缺失", "bx_tangent_diff_deg缺失"]
      and n["completeness"] == "missing")

# --- 5. 非 through_arc 的 bx_b 缺失是真缺失（防御分支） ---
n = mcec.normalize_evidence_fields(
    ce(kind="coincident_bx", supporting=[{"bx_a": "X"}]),
    audit(supporting_sources=[{"bx_a": "X"}]), [], {"CE": [{}]}, "CE")
check("5a coincident_bx 缺 bx_b：进 required、不进 informational",
      n["required"] == ["bx_b缺失（对侧 BX 应存在）"]
      and n["informational"] == [])
check("5b 非切线必需缺失也拉下完整度（不出现 complete + 必需缺失非空）",
      n["completeness"] == "partial")

# --- 6. 一致性断言：ranking 说一套、详情说一套时必须抛错 ---
n = mcec.normalize_evidence_fields(
    ce(), audit(), [], {"CE055": [{}]}, "CE055")
try:
    mcec.assert_evidence_consistency(
        "CE055", n,
        {"missing_fields": ["bx_tangent_diff_deg"],
         "evidence_completeness": "complete"})
    check("6a ranking 缺失多一项时断言抛错", False)
except ValueError:
    check("6a ranking 缺失多一项时断言抛错", True)
try:
    mcec.assert_evidence_consistency(
        "CE055", n, {"missing_fields": [], "evidence_completeness": "partial"})
    check("6b ranking 完整度不一致时断言抛错", False)
except ValueError:
    check("6b ranking 完整度不一致时断言抛错", True)

# --- 7. ranking 出现卡片无法分类的必需字段时生成即抛错 ---
try:
    mcec.normalize_evidence_fields(
        ce(), audit(), ["dist_units"], {"CE": [{}]}, "CE")
    check("7a ranking 缺失字段不在切线字段内时抛错", False)
except ValueError:
    check("7a ranking 缺失字段不在切线字段内时抛错", True)

# --- 8. 全量真实数据回归：v1 全部 22 组 JSON，逐 CE 核对 ---
v1_dir = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
bad = []
n_ce = 0
n_info = 0
for js_path in sorted(v1_dir.glob("CG*_evidence.json")):
    data = json.loads(js_path.read_text(encoding="utf-8"))
    ranking = {r["continuation_id"]: r for r in data["evidence_ranking"]}
    audit_map = {}
    # v1 JSON 不存 audit 明细：用 continuation_edges 自身字段重建等价输入
    #（bx_b / supporting_sources / kind 与 audit 同源，见 build_json）
    for c in data["continuation_edges"]:
        n_ce += 1
        n_info += len(c.get("missing_fields") or [])
        norm = mcec.normalize_evidence_fields(
            {"kind": c.get("kind"), "bx_b": c.get("bx_b"),
             "supporting": c.get("supporting_sources"),
             "bx_tangent_diff_deg": c.get("bx_tangent_diff_deg"),
             "arc_tangent_diff_deg": c.get("arc_tangent_diff_deg")},
            {"bx_b": c.get("bx_b"),
             "supporting_sources": c.get("supporting_sources")},
            ranking[c["continuation_id"]].get("missing_fields"),
            # v1 JSON 的 curve_overlap.overlap_relations 即 rel 存在性
            {c["continuation_id"]: c["curve_overlap"]["overlap_relations"]}
            if c["curve_overlap"]["overlap_relations"] else {},
            c["continuation_id"])
        try:
            mcec.assert_evidence_consistency(
                c["continuation_id"], norm,
                ranking[c["continuation_id"]])
        except ValueError as exc:
            bad.append(str(exc))
        # v1 的 missing_fields 应逐字等于新口径的 required + informational
        if sorted(c.get("missing_fields") or []) != sorted(
                norm["required"] + norm["informational"]):
            bad.append("%s: v1 缺失项与新口径分类并集不一致" % c["continuation_id"])
check("8a 全量 22 组 49 条 CE：规范化后必需缺失与 ranking 一致（矛盾归零）",
      not bad and n_ce == 49)
if bad:
    for b in bad[:10]:
        print("  BAD: " + b)
check("8b 全量说明性缺失共 81 项（45 条 through_arc 的 bx_b 说明 + "
      "36 条 supporting 为空说明），不再冒充必需缺失",
      n_info == 81)

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
for n in fails:
    print("FAILED: " + n)
sys.exit(1 if fails else 0)
