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
            entry["manual_truth_verdict"] = (
                data.get("manual_truth", {}).get("verdict"))
            entry["card_version"] = data.get("card_version", "v1")
        out[gid] = entry
    return out


def inventory_visual():
    out = {}
    for d in VISUAL_DIRS:
        files = []
        for p in sorted(d.iterdir()):
            if not p.is_file():
                continue
            files.append({"name": p.name, "bytes": p.stat().st_size,
                          "sha256": sha256(p)})
        out[d.relative_to(_PROJECT_ROOT).as_posix()] = {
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
    manifest = {
        "generated_by": "code/make_evidence_manifest.py",
        "generated_at": "2026-12-12",
        "baseline_remote_main": remote.get("baseline_remote_main"),
        "remote_inventory": {
            "source": remote.get("source"),
            "verified_at": remote.get("verified_at"),
            "method": remote.get("method"),
        },
        "cards_v1_dir": V1_DIR.relative_to(_PROJECT_ROOT).as_posix(),
        "cards_v2_dir": V2_DIR.relative_to(_PROJECT_ROOT).as_posix(),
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
            "manual_truth_all_unannotated": all(
                g.get("manual_truth_verdict") == "未标注"
                for g in list(v1.values()) + list(v2.values())),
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
