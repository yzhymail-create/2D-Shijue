# -*- coding: utf-8 -*-
"""表横线复审处置（2026-12-14，用户拍板按 GPT 独立复审结论办）。

依据：GPT 独立复审报告（Draft PR #5，docs/GPT_表横线材料独立复审报告_20261214.md）
+ 完整性独立检查（qa/table_line_rereview_20261214/，说明见
docs/表横线复审材料说明_20261214.md）。

处置：
1. 撤销 L01–L18 旧「已人工确认」：原确认是同模型两轮判读 + 空 overlay，
   不成立。旧字段保留作审计轨迹，不删除。
2. 18 条记为「表格行线（GPT独立复审定性，2026-12-14）」。
3. 三块 23 个表格网格 y 位置整体排除出主路径/分支/长度计算，
   位置清单写入 results.json 的 table_rule_rereview_disposition。
4. 不扩大为第十九轮总体验收通过；全方向完整性门禁（竖/斜/弧/断续线）
   未覆盖，另卡补。

幂等：重复运行结果一致。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "qa" / "muse_tile_audit_20261213" / "results.json"

NEW_STATUS = "表格行线（GPT独立复审定性，2026-12-14）"
GRID_Y_23 = [1116, 1166, 1216, 1284, 1334, 1384, 1434, 1484, 1534, 1584,
             1634, 1684, 1734, 1784, 1834, 1885, 1935, 1985, 2035, 2085,
             2135, 2191, 2271]
GRID_TILES = ["T_r04_c06", "T_r04_c09", "T_r04_c10"]


def main():
    d = json.loads(RESULTS.read_text(encoding="utf-8"))
    changed = 0
    entries = list(d.get("table_rule_crops", []))
    for tile in d.get("tiles", {}).values():
        entries.extend(tile.get("table_rules", []))
    for crop in entries:
        if crop.get("manual_check_status") != NEW_STATUS:
            crop.setdefault("manual_check_status_revoked",
                            crop.get("manual_check_status"))
            crop["manual_check_status"] = NEW_STATUS
            changed += 1
    d["table_rule_rereview_disposition"] = {
        "date": "2026-12-14",
        "basis": "GPT 独立复审（PR #5）+ 完整性独立检查"
                 "（qa/table_line_rereview_20261214/）",
        "revoked": "L01–L18 旧「已人工确认」撤销：同模型两轮判读、"
                   "overlay 为空、候选全集不完整（18/69 块级观测），"
                   "旧字段保留作审计轨迹",
        "verdict": "L01–L18 均为表格行分隔线，非线束导线",
        "table_grid_y_positions_px": GRID_Y_23,
        "table_grid_tiles": GRID_TILES,
        "exclusion_rule": "23 个 y 位置构成连续表格网格，整体排除出"
                          "主路径/分支/长度计算",
        "not_covered": "完整性检查只覆盖连续水平长线；竖线/斜线/弧线/"
                       "断续线未覆盖，全方向完整性门禁另卡补",
        "scope_limit": "本处置不等于第十九轮总体验收通过；"
                       "DXF 实体级语义未审查",
    }
    RESULTS.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"updated crops: {changed}, disposition written")


if __name__ == "__main__":
    main()
