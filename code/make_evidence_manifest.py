# -*- coding: utf-8 -*-
"""证据材料机器清点（GPT 第十四轮补充核验 §6 第 2 条，2026-12-12）。

清点 22 组冲突证据卡（v1 生成版 + v2 口径修复版）与两套整图/验收
核对材料，输出 manifest.json。只读本地文件 + 一份远程清点输入
（--remote-inventory，人工用只读 GitHub API 核对后写入，文件自带
核对方法与时间）；不改生产代码、不推仓。

清点项（每组）：JSON 数、PNG 数、可解码数（PIL verify）、CE 数、
tile 数、人工真值状态、远程 base64 入仓状态、SHA256。
可解码 = PIL 能打开并 verify 通过；远程状态只认 remote-inventory
文件里的实测记录，不猜。

运行：~/workspace/.py312/python/bin/python3.12 \\
    code/make_evidence_manifest.py \\
    --remote-inventory qa/stitch_pilot/conflict_evidence_cards_20261212/remote_inventory_20261212.json
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。）
产物：qa/stitch_pilot/conflict_evidence_cards_20261212/manifest.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

V1_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
V2_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261212"
VISUAL_DIRS = [
    _PROJECT_ROOT / "qa/work_acceptance_r03c04/visual_check_20261208",
    _PROJECT_ROOT / "qa/stitch_pilot/whole_image_check_20261208",
]

# 真值质量门（GPT 第十六轮 F16-02，2026-12-12）：
# v1 本轮已标注，预期分布由显式配置锁定；未来允许新分布时改此处预期值，
# 不要静默放行。v2 仍为未标注预期状态，不与 v1 混算。
ALLOWED_VERDICTS = {"合法连接", "重复观测", "无法判断", "未标注"}
EXPECTED_V1_DISTRIBUTION = {"合法连接": 11, "重复观测": 10, "无法判断": 1}
EXPECTED_V2_VERDICT = "未标注"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decodable_png(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def inventory_cards(cards_dir):
    out = {}
    for i in range(1, 23):
        gid = "CG%03d" % i
        js = cards_dir / ("%s_evidence.json" % gid)
        png = cards_dir / ("%s_evidence.png" % gid)
        b64 = cards_dir / ("%s_evidence.png.b64.txt" % gid)
        entry = {"json_present": js.is_file(),
                 "png_present": png.is_file(),
                 "png_decodable": decodable_png(png) if png.is_file() else False,
                 "png_sha256": sha256(png) if png.is_file() else None,
                 "png_bytes": png.stat().st_size if png.is_file() else None,
                 "b64_present_local": b64.is_file(),
                 "b64_bytes": b64.stat().st_size if b64.is_file() else None}
        if js.is_file():
            data = json.loads(js.read_text(encoding="utf-8"))
            entry["ce_count"] = len(data.get("continuation_edges", []))
            entry["ce_ids"] = [c["continuation_id"]
                               for c in data.get("continuation_edges", [])]
            entry["tile_count"] = len(data.get("tiles", []))
            mt = data.get("manual_truth", {}) or {}
            entry["manual_truth_verdict"] = mt.get("verdict")
            entry["manual_truth_winner_ce"] = mt.get("winner_ce")
            entry["manual_truth_duplicate_ces"] = mt.get("duplicate_ces")
            entry["manual_truth_per_ce"] = mt.get("per_ce")
            entry["card_version"] = data.get("card_version", "v1")
        out[gid] = entry
    return out


def check_truth_gates(v1, v2):
    """真值质量门（GPT 第十六轮 F16-02）：返回问题列表，空表 = 通过。

    v1：22/22 均有 manual_truth、verdict 在允许值内且不得残留“未标注”；
    组级分类总数与 EXPECTED_V1_DISTRIBUTION 一致；winner/duplicate_ces/
    per_ce 基本不变式。v2：22/22 均应为预期状态“未标注”，不与 v1 混算。
    """
    problems = []
    for gid in sorted(v1):
        g = v1[gid]
        verdict = g.get("manual_truth_verdict")
        if verdict is None:
            problems.append("%s v1 缺 manual_truth" % gid)
            continue
        if verdict not in ALLOWED_VERDICTS:
            problems.append("%s v1 verdict 非法：%r" % (gid, verdict))
            continue
        if verdict == "未标注":
            problems.append("%s v1 仍为未标注（本轮已标注组不得残留未标注）" % gid)
            continue
        ce_ids = g.get("ce_ids") or []
        per_ce = g.get("manual_truth_per_ce")
        winner = g.get("manual_truth_winner_ce")
        dups = g.get("manual_truth_duplicate_ces")
        if not isinstance(per_ce, dict):
            problems.append("%s v1 per_ce 应为对象" % gid)
            continue
        if not all(isinstance(k, str) and isinstance(v, str)
                   for k, v in per_ce.items()):
            problems.append("%s v1 per_ce 键/值应为字符串" % gid)
            continue
        if set(per_ce.values()) - {"胜者", "非胜者", "无法判断"}:
            problems.append("%s v1 per_ce 含值域外取值" % gid)
        if not isinstance(dups, list):
            problems.append("%s v1 duplicate_ces 应为列表" % gid)
            dups = []
        if not all(isinstance(d, str) for d in dups):
            problems.append("%s v1 duplicate_ces 元素应为字符串" % gid)
            dups = [d for d in dups if isinstance(d, str)]
        if any(d not in ce_ids for d in dups):
            problems.append("%s v1 duplicate_ces 含组外 CE" % gid)
        if len(dups) != len(set(dups)):
            problems.append("%s v1 duplicate_ces 含重复项" % gid)
        if set(per_ce) != set(ce_ids):
            problems.append("%s v1 per_ce 键集合与 CE 清单不一致" % gid)
        if verdict == "合法连接":
            if winner is None or per_ce.get(winner) != "胜者":
                problems.append("%s v1 合法连接组 winner 不是唯一胜者" % gid)
            if any(v != "非胜者" for k, v in per_ce.items() if k != winner):
                problems.append("%s v1 合法连接组非 winner 的 per_ce 不全是非胜者"
                                % gid)
            if dups:
                problems.append("%s v1 合法连接组 duplicate_ces 应为空" % gid)
        if verdict == "重复观测":
            if winner is not None or not dups:
                problems.append(
                    "%s v1 重复观测组 winner 应为 null 且 duplicate_ces 非空" % gid)
            if "胜者" in per_ce.values():
                problems.append("%s v1 重复观测组 per_ce 不得含胜者" % gid)
        if verdict == "无法判断":
            if winner is not None or dups:
                problems.append("%s v1 无法判断组不得有胜者/重复" % gid)
            if any(v != "无法判断" for v in per_ce.values()):
                problems.append("%s v1 无法判断组 per_ce 应全为“无法判断”" % gid)
    counts = {}
    for g in v1.values():
        v = g.get("manual_truth_verdict")
        if v in EXPECTED_V1_DISTRIBUTION:
            counts[v] = counts.get(v, 0) + 1
    if counts != EXPECTED_V1_DISTRIBUTION:
        problems.append("v1 组级分类总数 %s 与预期 %s 不一致"
                        % (counts, EXPECTED_V1_DISTRIBUTION))
    for gid in sorted(v2):
        verdict = v2[gid].get("manual_truth_verdict")
        if verdict != EXPECTED_V2_VERDICT:
            problems.append("%s v2 verdict 应为预期状态“未标注”，实为 %r"
                            % (gid, verdict))
        if (v2[gid].get("manual_truth_winner_ce") is not None
                or v2[gid].get("manual_truth_duplicate_ces")
                or v2[gid].get("manual_truth_per_ce")):
            problems.append("%s v2 未标注状态不应含 winner/duplicate_ces/per_ce"
                            % gid)
    return problems


def _relpath(p):
    """项目内路径取相对路径，项目外（如测试临时目录）取绝对路径，不抛错。"""
    try:
        return p.relative_to(_PROJECT_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def inventory_visual():
    out = {}
    for d in VISUAL_DIRS:
        files = []
        for p in sorted(d.iterdir()):
            if not p.is_file():
                continue
            files.append({"name": p.name, "bytes": p.stat().st_size,
                          "sha256": sha256(p)})
        out[_relpath(d)] = {
            "files": files, "total_bytes": sum(f["bytes"] for f in files)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote-inventory", required=True,
                    help="远程清点输入 JSON（只读 API 核对后写入）")
    args = ap.parse_args()
    remote = json.loads(Path(args.remote_inventory).read_text(encoding="utf-8"))
    v1 = inventory_cards(V1_DIR)
    v2 = inventory_cards(V2_DIR)
    problems = []
    for gid in v1:
        if not v1[gid]["json_present"] or not v2[gid]["json_present"]:
            problems.append("%s JSON 缺失" % gid)
        if not v1[gid]["png_decodable"] or not v2[gid]["png_decodable"]:
            problems.append("%s PNG 不可解码" % gid)
        if v1[gid]["ce_count"] != v2[gid]["ce_count"]:
            problems.append("%s v1/v2 CE 数不一致" % gid)
        # 真值已标注不是问题（2026-12-12 写回后 v1 22 组均已标注；只记录 verdict，
        # 不再当问题报；旧口径“不是未标注即问题”随写回作废，见台账 §三十八）。
    remote_b64 = set(remote.get("remote_b64_present", []))
    for gid in v1:
        v1[gid]["remote_b64_present"] = (
            "%s_evidence.png.b64.txt" % gid) in remote_b64
    problems.extend(check_truth_gates(v1, v2))
    manifest = {
        "generated_by": "code/make_evidence_manifest.py",
        "generated_at": "2026-12-12",
        "baseline_remote_main": remote.get("baseline_remote_main"),
        "remote_inventory": {
            "source": remote.get("source"),
            "verified_at": remote.get("verified_at"),
            "method": remote.get("method"),
        },
        "cards_v1_dir": _relpath(V1_DIR),
        "cards_v2_dir": _relpath(V2_DIR),
        "summary": {
            "groups": 22,
            "v1_json": sum(1 for g in v1.values() if g["json_present"]),
            "v1_png": sum(1 for g in v1.values() if g["png_present"]),
            "v1_png_decodable": sum(
                1 for g in v1.values() if g["png_decodable"]),
            "v1_remote_b64": sum(
                1 for g in v1.values() if g["remote_b64_present"]),
            "v1_remote_b64_missing": sorted(
                gid for gid, g in v1.items()
                if not g["remote_b64_present"]),
            "v2_json": sum(1 for g in v2.values() if g["json_present"]),
            "v2_png": sum(1 for g in v2.values() if g["png_present"]),
            "v2_png_decodable": sum(
                1 for g in v2.values() if g["png_decodable"]),
            "v2_ce_total": sum(g.get("ce_count", 0) for g in v2.values()),
            # 旧 combined 字段 manual_truth_all_unannotated 已废弃（GPT 第十六轮
            # F16-02：v1 已标注、v2 未标注的混合场景下易误读为质量结论）；
            # 改为按版本分开的显式字段。
            "manual_truth_all_unannotated_v1": all(
                g.get("manual_truth_verdict") == "未标注"
                for g in v1.values()),
            "manual_truth_all_unannotated_v2": all(
                g.get("manual_truth_verdict") == "未标注"
                for g in v2.values()),
            # 写回后（2026-12-12）v1 22 组均已标注：按 verdict 计数，供复核。
            "manual_truth_annotated_v1": {
                v: sum(1 for g in v1.values()
                       if g.get("manual_truth_verdict") == v)
                for v in sorted({g.get("manual_truth_verdict")
                                 for g in v1.values()})},
            "manual_truth_annotated_v2": {
                v: sum(1 for g in v2.values()
                       if g.get("manual_truth_verdict") == v)
                for v in sorted({g.get("manual_truth_verdict")
                                 for g in v2.values()})},
        },
        "groups": {gid: {"v1": v1[gid], "v2": v2[gid]}
                   for gid in sorted(v1)},
        "visual_materials": inventory_visual(),
        "visual_materials_remote": remote.get("visual_materials_remote"),
        "regeneration": {
            "cards": "PYTHONPATH=.pylibs <py312>/python3.12 "
                     "code/make_conflict_evidence_cards.py（v2，写新目录；"
                     "重跑逐字节一致，2026-12-12 实测）",
            "visual_check": "qa/work_acceptance_r03c04/visual_check_20261208/"
                            "make_visual_check.py + make_table.py",
            "whole_image": "qa/stitch_pilot/whole_image_check_20261208/"
                           "build_data.py + draw_whole_image.py",
        },
        "problems": problems,
    }
    out_path = V2_DIR / "manifest.json"
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print("清点：v1 JSON %d/22，PNG %d/22，可解码 %d/22，远程 base64 %d/22"
          % (manifest["summary"]["v1_json"], manifest["summary"]["v1_png"],
             manifest["summary"]["v1_png_decodable"],
             manifest["summary"]["v1_remote_b64"]))
    print("清点：v2 JSON %d/22，PNG %d/22，可解码 %d/22，CE 共 %d 条"
          % (manifest["summary"]["v2_json"], manifest["summary"]["v2_png"],
             manifest["summary"]["v2_png_decodable"],
             manifest["summary"]["v2_ce_total"]))
    print("清点：远程缺 base64：%s"
          % "、".join(manifest["summary"]["v1_remote_b64_missing"]))
    print("清点：问题 %d 项" % len(problems))
    for p in problems:
        print("  PROBLEM: " + p)
    print("完成：%s" % out_path)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
