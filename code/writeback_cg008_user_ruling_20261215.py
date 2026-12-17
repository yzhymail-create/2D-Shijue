#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CG008 用户拍板写回（2026-12-15 用户裁定，2026-12-16 执行）。

用户裁定：CG008 是一条线 N15→IP81（超声波雷达），长度 100；
CE064/CE065 为同一分支重复观测。GPT 盲审一致。
写回 v1 卡 manual_truth：verdict 无法判断→重复观测，
duplicate_ces=[CE064,CE065]，旧值保留 *_revoked 审计字段。
同步更新冻结输入 manifest 中该文件字节/SHA-256 并注明原因，
否则 R6 门禁会把合法写回当输入篡改停组。幂等。
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARD_REL = "qa/stitch_pilot/conflict_evidence_cards_20261210/CG008_evidence.json"
MANIFEST_REL = "qa/gpt_image_analysis_20261213/input_manifest_frozen.json"


def main():
    card_path = ROOT / CARD_REL
    card = json.loads(card_path.read_text(encoding="utf-8"))
    mt = card["manual_truth"]
    if (mt.get("verdict") == "重复观测"
            and mt.get("duplicate_ces") == ["CE064", "CE065"]
            and mt.get("per_ce") == {"CE064": "无法判断",
                                     "CE065": "无法判断"}):
        print("already written back, skip card")
    elif mt.get("verdict") == "重复观测":
        # per_ce 三值契约修正（2026-12-16）：旧写回 per_ce=重复观测
        # 属未定义枚举，改回无法判断（无法二选一），其余字段不动。
        mt["per_ce"] = {"CE064": "无法判断", "CE065": "无法判断"}
        card_path.write_text(
            json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
        print("card per_ce normalized to three-value contract")
    else:
        assert mt.get("verdict") == "无法判断", mt.get("verdict")
        mt["verdict_revoked"] = mt["verdict"]
        mt["annotator_revoked"] = mt.get("annotator")
        mt["note_revoked"] = mt.get("note")
        mt["per_ce_revoked"] = mt.get("per_ce")
        mt["verdict"] = "重复观测"
        mt["duplicate_ces"] = ["CE064", "CE065"]
        mt["per_ce"] = {"CE064": "无法判断", "CE065": "无法判断"}
        mt["annotator"] = "用户拍板（2026-12-15）"
        mt["annotated_at"] = "2026-12-15"
        mt["confidence"] = "高"
        mt["note"] = ("用户裁定一条线 N15→IP81（超声波雷达），长度 100，"
                      "旁有覆盖物符号（圈 C 非卡扣），邻线 55 归 IP100；"
                      "CE064 为图块边缘截断残段、CE065 完整观测，"
                      "同一分支重复观测。GPT 盲审一致。"
                      "证据 qa/cg008_evidence_20261214/。")
        card_path.write_text(
            json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
        print("card written back")
    data = card_path.read_bytes()
    man_path = ROOT / MANIFEST_REL
    man = json.loads(man_path.read_text(encoding="utf-8"))
    entry = man["files"][CARD_REL]
    new = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if entry != new:
        man["files"][CARD_REL] = new
        _sentence = (" CG008 v1 真值 JSON 于 2026-12-16 按用户 2026-12-15 拍板"
                     "写回（无法判断→重复观测，旧值保留审计字段），"
                     "冻结值同步更新。")
        if _sentence.strip() not in man.get("note", ""):
            man["note"] = man.get("note", "") + _sentence
        man_path.write_text(
            json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
        print("manifest updated", new)
    else:
        print("manifest already in sync")


if __name__ == "__main__":
    main()
