# -*- coding: utf-8 -*-
"""CG021 hydrogen 最终确认写回（一次性，2026-12-13）。

背景：CG021 整组结论“重复观测”已于 2026-12-12 由 flash-lite §6 复核写回
（confidence=中，note 写明待 hydrogen 最终确认）。2026-12-13 16:01 CST
hydrogen 额度恢复后一次调用成功，看 CG021 v2 卡（PNG + JSON 精简摘要）后
同意“重复观测”、度数 2，置信度由中升为高；逐 CE 仍无法判断单条胜者。
本脚本只改 CG021 一个 JSON 的 manual_truth 字段，其余逐字节不动。

写回规则（与 code/writeback_manual_truth_20261212.py 同款口径）：
- 前置校验：当前 manual_truth 必须恰为 §6 flash-lite 状态
  （verdict=重复观测、confidence=中、review_model=gemini-flash-lite-latest、
  review_round=§6 复核（v2 卡）、winner=null、duplicate_ces=[CE100, CE102]、
  per_ce 全“无法判断”），否则拒绝、不写任何文件。
- 新值唯一来源：writeback_manual_truth_20261212.WRITEBACK["CG021"]（已同步更新）。
- 两阶段落盘：先在内存生成目标内容并校验结构不变式（重复观测组无胜者、
  duplicate_ces 非空、per_ce 无胜者、CE 清单一致），再经
  writeback_manual_truth_20261212.apply_writeback 原子替换（临时文件 +
  备份恢复）。重跑时前置校验拒绝（fail-closed，不写文件）；非静默幂等跳过——目标值与旧值在
  confidence/review_model/review_round/note 四处不同，跳过分支到不了。

运行：~/workspace/.py312/python/bin/python3.12 code/confirm_cg021_hydrogen_20261213.py
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=$HOME/workspace/.pylibs 按需。）
"""
import json
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

import writeback_manual_truth_20261212 as wb

V1_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
GID = "CG021"

# §6 flash-lite 状态：唯一允许的旧值（任一字段不符即拒绝）。
EXPECTED_OLD = {
    "verdict": "重复观测",
    "confidence": "中",
    "review_model": "gemini-flash-lite-latest",
    "review_round": "§6 复核（v2 卡）",
    "winner_ce": None,
    "duplicate_ces": ["CE100", "CE102"],
    "per_ce": {"CE100": "无法判断", "CE102": "无法判断"},
}


def main():
    path = V1_DIR / ("%s_evidence.json" % GID)
    wb._require(path.is_file(), "缺文件 %s" % path)
    data = json.loads(path.read_text(encoding="utf-8"))
    old = data["manual_truth"]
    for k, v in EXPECTED_OLD.items():
        wb._require(old.get(k) == v,
                    "%s 旧值 %s 不是 §6 flash-lite 状态：%r（实得 %r），拒绝写回"
                    % (GID, k, v, old.get(k)))
    verdict, winner, dups, conf, model, rnd, per_ce, note = wb.WRITEBACK[GID]
    new_truth = {
        "verdict": verdict,
        "options": list(old["options"]),
        "annotator": wb.ANNOTATOR,
        "annotated_at": wb.ANNOTATED_AT,
        "confidence": conf,
        "note": note,
        "winner_ce": winner,
        "duplicate_ces": list(dups),
        "review_model": model,
        "review_round": rnd,
        "per_ce": dict(per_ce),
    }
    if old == new_truth:
        print("%s 已是目标值，跳过" % GID)
        return 0
    # 结构不变式（与 writeback_manual_truth_20261212.build_writeback 同款）。
    ce_ids = [c["continuation_id"] for c in data["continuation_edges"]]
    wb._require(set(per_ce) == set(ce_ids), "per_ce 与 CE 清单不一致")
    wb._require(verdict == "重复观测" and winner is None and dups,
                "重复观测组 winner 应为 null 且 duplicate_ces 非空")
    wb._require("胜者" not in per_ce.values(), "重复观测组 per_ce 不得含胜者")
    wb._require(conf in wb.ALLOWED_CONFIDENCE, "confidence 不在允许值内")
    wb._require(verdict in old["options"], "verdict 不在选项内")
    wb._require(set(old) == set(new_truth),
                "manual_truth 字段集合变化：%s vs %s"
                % (sorted(old), sorted(new_truth)))
    data["manual_truth"] = new_truth
    wb.apply_writeback({GID: (path, json.dumps(data, ensure_ascii=False, indent=1))})
    print("%s 写回完成：confidence 中 → 高，review_model → %s，review_round → %s"
          % (GID, model, rnd))
    print("  verdict：重复观测（不变）；winner_ce：null（不变）；"
          "duplicate_ces：CE100、CE102（不变）；per_ce：全无法判断（不变）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
