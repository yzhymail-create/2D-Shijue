#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""18 条表横线 Gimi 逐条看图确认写回（一次性脚本，2026-12-13）。

背景：GPT 第十九轮复核 F6 要求 18 条表横线逐条留证据、逐条确认，不能把
筛查阴性解释为不存在漏线。2026-12-13 Gimi（gemini-4-hydrogen）逐条看
证据图判完：18/18“不是漏线”（L01–L14 置信度 99%，L15–L18 100%），
同日 hydrogen 第二次独立复核 18/18 一致（L01–L14 置信度 100%）。
证据包：qa/muse_tile_audit_20261213/table_rule_evidence/
汇总：同目录 表横线18条逐条判读_20261213.md

写回内容（两处，须一致）：
1. code/muse_tile_audit_20261213.py 的 TABLE_RULE_MANUAL_CHECKED：
   加进 18 个 (tile, 中心 y px) 键（按代码注释的设计，逐条键查，
   不按块 blanket 标记）。重跑审计脚本时状态自动为已确认。
2. qa/muse_tile_audit_20261213/results.json：
   18 条在 table_rule_crops 与 tiles[块].table_rules 两处镜像条目
   同步写回：manual_check_status -> "已人工确认（逐条看图确认）"，
   并加 manual_verdict / manual_confidence / manual_reviewer /
   manual_evidence / manual_checked_at；顶层加
   table_rule_manual_writeback provenance 块。

Fail-closed：前置校验任一不符即 exit 1、不写任何文件。
- 18 行每行在两处镜像中恰好各命中 1 条，且原状态为“待人工确认”、
  无 manual_verdict 字段；中心图面坐标与汇总表一致。
- 18 张证据图存在。
- 代码文件含 `TABLE_RULE_MANUAL_CHECKED = set()` 原文。
已写回且内容完全一致时幂等跳过（exit 0，不改文件）；已写回但内容
不一致时 exit 1，不静默覆盖。

只动本轮 18 条表横线；missed_wire_like_screened 与其它条目不动；
不改生产逻辑；不推仓（推仓等 GitHub 写权限恢复后随下一批）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "qa/muse_tile_audit_20261213/results.json"
CODE = ROOT / "code/muse_tile_audit_20261213.py"
EVIDENCE_DIR = ROOT / "qa/muse_tile_audit_20261213/table_rule_evidence"
SUMMARY = EVIDENCE_DIR / "表横线18条逐条判读_20261213.md"

CONFIRMED = "已人工确认（逐条看图确认）"
PENDING = "待人工确认"
REVIEWER = "gemini-4-hydrogen（Gimi 逐条看图，2026-12-13）"
CHECKED_AT = "2026-12-13"

# (线号, 块, 中心 y px, 中心图面坐标, 置信度, 证据图文件名)
ROWS = [
    ("L01", "T_r04_c06", 1384, (27757.9, 61.0), 0.99, "L01_T_r04_c06_evidence_20261213_164952.png"),
    ("L02", "T_r04_c06", 1434, (27757.9, 54.8), 0.99, "L02_T_r04_c06_evidence_20261213_164952.png"),
    ("L03", "T_r04_c06", 1534, (27757.9, 42.2), 0.99, "L03_T_r04_c06_evidence_20261213_164952.png"),
    ("L04", "T_r04_c06", 1584, (27757.9, 36.0), 0.99, "L04_T_r04_c06_evidence_20261213_164952.png"),
    ("L05", "T_r04_c06", 1634, (27757.9, 29.8), 0.99, "L05_T_r04_c06_evidence_20261213_164952.png"),
    ("L06", "T_r04_c06", 1684, (27757.9, 23.5), 0.99, "L06_T_r04_c06_evidence_20261213_164952.png"),
    ("L07", "T_r04_c06", 1734, (27757.9, 17.2), 0.99, "L07_T_r04_c06_evidence_20261213_164952.png"),
    ("L08", "T_r04_c06", 1784, (27757.9, 11.0), 0.99, "L08_T_r04_c06_evidence_20261213_164952.png"),
    ("L09", "T_r04_c06", 2085, (27757.9, -26.6), 0.99, "L09_T_r04_c06_evidence_20261213_164952.png"),
    ("L10", "T_r04_c06", 2135, (27757.9, -32.9), 0.99, "L10_T_r04_c06_evidence_20261213_164952.png"),
    ("L11", "T_r04_c09", 2085, (28973.9, -26.6), 0.99, "L11_T_r04_c09_evidence_20261213_164952.png"),
    ("L12", "T_r04_c09", 2135, (28973.9, -32.9), 0.99, "L12_T_r04_c09_evidence_20261213_164952.png"),
    ("L13", "T_r04_c09", 2191, (28973.9, -39.9), 0.99, "L13_T_r04_c09_evidence_20261213_164952.png"),
    ("L14", "T_r04_c09", 2271, (28973.9, -49.9), 0.99, "L14_T_r04_c09_evidence_20261213_164952.png"),
    ("L15", "T_r04_c10", 2085, (28977.6, -26.6), 1.00, "L15_T_r04_c10_evidence_20261213_164952.png"),
    ("L16", "T_r04_c10", 2135, (28977.6, -32.9), 1.00, "L16_T_r04_c10_evidence_20261213_164952.png"),
    ("L17", "T_r04_c10", 2191, (28977.6, -39.9), 1.00, "L17_T_r04_c10_evidence_20261213_164952.png"),
    ("L18", "T_r04_c10", 2271, (28977.6, -49.9), 1.00, "L18_T_r04_c10_evidence_20261213_164952.png"),
]


def fail(msg):
    print("FAIL: " + msg, file=sys.stderr)
    sys.exit(1)


def main():
    # ---- 前置校验：汇总表中心坐标与本脚本 ROWS 一致 ----
    text = SUMMARY.read_text(encoding="utf-8")
    for line_no, tile, _y, center, _c, _f in ROWS:
        m = re.search(re.escape(line_no) + r" \| " + re.escape(tile)
                      + r" \| \(([-\d.]+), ([-\d.]+)\)", text)
        if not m:
            fail(f"汇总表无 {line_no} 行")
        if (float(m.group(1)), float(m.group(2))) != center:
            fail(f"{line_no} 中心坐标与汇总表不一致")

    # ---- 前置校验：证据图存在 ----
    for line_no, _t, _y, _c, _cf, fname in ROWS:
        if not (EVIDENCE_DIR / fname).is_file():
            fail(f"{line_no} 证据图缺失：{fname}")

    # ---- 前置校验：results.json 两处镜像恰好各 1 条、原状态待确认 ----
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    crops = data["table_rule_crops"]
    already = 0
    for line_no, tile, y, center, conf, fname in ROWS:
        hits = [c for c in crops
                if c["tile"] == tile and c["center_px"][1] == y]
        if len(hits) != 1:
            fail(f"{line_no} table_rule_crops 命中 {len(hits)} 条")
        tile_entries = [m for m in data["tiles"][tile]["table_rules"]
                        if m["center_px"][1] == y]
        if len(tile_entries) != 1:
            fail(f"{line_no} tiles[{tile}].table_rules 命中 {len(tile_entries)} 条")
        entry = tile_entries[0]
        if list(entry["center_drawing"]) != list(center):
            fail(f"{line_no} center_drawing 与汇总表不一致")
        for where, e in (("crops", hits[0]), ("tile", entry)):
            if e.get("manual_verdict") is not None:
                want = {"manual_check_status": CONFIRMED,
                        "manual_verdict": "不是漏线",
                        "manual_confidence": conf,
                        "manual_reviewer": REVIEWER,
                        "manual_evidence": "qa/muse_tile_audit_20261213/table_rule_evidence/" + fname,
                        "manual_checked_at": CHECKED_AT}
                if all(e.get(k) == v for k, v in want.items()):
                    already += 1
                else:
                    fail(f"{line_no} {where} 已有不一致的写回内容，拒绝覆盖")
            elif e.get("manual_check_status") != PENDING:
                fail(f"{line_no} {where} 原状态不是待人工确认：{e.get('manual_check_status')}")
    if already == 36:
        print("already written: 18 lines x 2 mirrors identical, no change")
        return 0
    if already:
        fail(f"部分已写回（{already}/36），拒绝半写状态")

    # ---- 前置校验：代码文件含待替换的空集合原文 ----
    code_text = CODE.read_text(encoding="utf-8")
    if "TABLE_RULE_MANUAL_CHECKED = set()" not in code_text:
        fail("代码文件无 TABLE_RULE_MANUAL_CHECKED = set() 原文")

    # ---- 两阶段写回：先在内存里改完，再落盘 ----
    keys = sorted({(tile, y) for _ln, tile, y, _c, _cf, _f in ROWS})
    new_code = code_text.replace(
        "TABLE_RULE_MANUAL_CHECKED = set()",
        "TABLE_RULE_MANUAL_CHECKED = {\n"
        + "".join(f"    ({tile!r}, {y}),\n" for tile, y in keys)
        + "}  # 2026-12-13 Gimi hydrogen 逐条看图确认 18/18 不是漏线（见写回脚本）",
        1)
    for line_no, tile, y, _center, conf, fname in ROWS:
        ev = "qa/muse_tile_audit_20261213/table_rule_evidence/" + fname
        for e in ([c for c in crops if c["tile"] == tile and c["center_px"][1] == y]
                  + [m for m in data["tiles"][tile]["table_rules"]
                     if m["center_px"][1] == y]):
            e["manual_check_status"] = CONFIRMED
            e["manual_verdict"] = "不是漏线"
            e["manual_confidence"] = conf
            e["manual_reviewer"] = REVIEWER
            e["manual_evidence"] = ev
            e["manual_checked_at"] = CHECKED_AT
    data["table_rule_manual_writeback"] = {
        "date": CHECKED_AT,
        "reviewer": REVIEWER,
        "model": "gemini-4-hydrogen",
        "verdict": "18/18 不是漏线，0 漏线，0 判不了",
        "recheck": "同日 hydrogen 第二次独立复核 18/18 一致（L01–L14 置信度 100%）",
        "evidence_dir": "qa/muse_tile_audit_20261213/table_rule_evidence/",
        "summary": "qa/muse_tile_audit_20261213/table_rule_evidence/表横线18条逐条判读_20261213.md",
        "note": "叠加图三块为空（与原图逐像素相同、无标记），判读依据原图裁切，未对照叠加图。",
    }
    # 落盘：results.json 保持 indent=1、无尾换行（与生成格式一致）
    RESULTS.write_text(json.dumps(data, indent=1, ensure_ascii=False),
                       encoding="utf-8")
    CODE.write_text(new_code, encoding="utf-8")

    # ---- 写后复核 ----
    data2 = json.loads(RESULTS.read_text(encoding="utf-8"))
    n = sum(1 for c in data2["table_rule_crops"]
            if c.get("manual_check_status") == CONFIRMED
            and c.get("manual_verdict") == "不是漏线")
    n2 = sum(1 for t in data2["tiles"].values()
             for m in t.get("table_rules", [])
             if m.get("manual_check_status") == CONFIRMED
             and m.get("manual_verdict") == "不是漏线")
    assert n == 18 and n2 == 18, f"复核失败：crops {n}/18，tiles {n2}/18"
    print(f"wrote back 18/18 table lines (crops {n}, tile mirrors {n2}); "
          f"code set now has {len(keys)} keys")
    return 0


if __name__ == "__main__":
    sys.exit(main())
