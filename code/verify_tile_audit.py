# -*- coding: utf-8 -*-
"""卡 B：逐文件核验本地审计包与 Dropbox 包是否同一份（F5）。

核验内容（每文件）：SHA-256、字节数、PNG 解码（能完整解码 + 尺寸/模式，
模式双侧不一致记 png_mode_mismatch）、JSON 可解析；另交叉核对各块
`_audit.json` 内嵌的 `files[].sha256/bytes` 与实测值是否一致，并反向
核对 `files[]` 有无指向不存在文件的幽灵条目（audit_json_ghost_entry）。
`_audit.json` 自身条目 sha256 为 null，是自指、无法内嵌自身哈希，属
设计如此；但自身条目的 bytes 须与实测文件大小一致，不一致记
audit_json_embedded_mismatch（状态仍为 self_audit_json，不另立状态名）。
Dropbox 侧另核对：镜像目录实有文件与 manifest 的差分（多余文件记
dropbox_only_files 并影响退出码）、Dropbox 字节数与 manifest 尺寸
（dropbox_size_vs_manifest_mismatch）。

只读不改：不写本地包、不写 Dropbox 镜像，只写核验清单（CSV + JSON）。
Dropbox 包须事先用官方 CLI 整包下载到 --dropbox-dir（见 /tmp/download_db_tile_audit.sh），
本脚本不调任何网络接口。

边界（本次仍未闭合，见报告“结论边界”）：manifest 由 Dropbox list_folder
导出、镜像目录由 manifest 派生下载，脚本只能发现镜像内多余文件，不能
独立证明 Dropbox 上没有 manifest 漏列的第 202 个文件；真凭据须二次
list_folder 差分（卡 C/下轮审计脚本修订时落地）。

用法（项目根目录）：
  ~/workspace/.py312/python/bin/python3.12 code/verify_tile_audit.py \
    --local-dir qa/tile_audit_20261213 \
    --dropbox-dir /tmp/db_tile_audit_20261213 \
    --manifest /tmp/db_manifest.json \
    --out-csv qa/cardB_file_checklist_20261213_HHMMSS.csv \
    --out-json qa/cardB_file_checklist_20261213_HHMMSS.json

退出码：0 = 201 文件全部一致、无缺失/多余、无内嵌核对失败且 Dropbox
镜像无 manifest 外文件；1 = 有不一致/缺失/多余、内嵌核对失败或核验
本身失败。结论只写核验到的事实：清单对得上 ≠ 内容没问题（内容正确性
属审计逻辑层，不属卡 B）。
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_file(path):
    """返回 {exists, size, sha256, kind, png_ok, png_size, png_mode, json_ok, error}。"""
    info = {"exists": False, "size": None, "sha256": None, "kind": None,
            "png_ok": None, "png_size": None, "png_mode": None,
            "json_ok": None, "error": None}
    if not path.is_file():
        info["error"] = "missing"
        return info
    info["exists"] = True
    try:
        info["size"] = path.stat().st_size
        info["sha256"] = sha256_of(path)
    except OSError as e:
        info["error"] = "read_error: %s" % e
        return info
    suffix = path.suffix.lower()
    if suffix == ".png":
        info["kind"] = "png"
        try:
            with Image.open(path) as im:
                im.load()
                info["png_size"] = list(im.size)
                info["png_mode"] = im.mode
            info["png_ok"] = True
        except Exception as e:  # noqa: BLE001 - 解码失败即记失败，不中断整轮
            info["png_ok"] = False
            info["error"] = "png_decode_failed: %s" % e
    elif suffix in (".json", ".md", ".py", ".txt"):
        info["kind"] = suffix.lstrip(".")
        if suffix == ".json":
            try:
                with open(path, encoding="utf-8") as f:
                    json.load(f)
                info["json_ok"] = True
            except Exception as e:  # noqa: BLE001
                info["json_ok"] = False
                info["error"] = "json_parse_failed: %s" % e
    else:
        info["kind"] = "other"
    return info


def audit_embedded_check(local_dir, rel):
    """核对某块 _audit.json 内嵌 files[] 与实测值。返回 (status, detail)。

    status: ok / mismatch / no_audit_json / unreadable / not_a_tile_audit_json
    / self_audit_json（仅 _audit.json 自身行；其自身条目 bytes 已实核）。
    只核对 name/bytes/sha256 三字段。_audit.json 自身条目 sha256 为 null
    属自指设计、不判不一致，但 bytes 须与实测文件大小一致，否则记
    mismatch（2026-12-13 双查红 1：此前自身行直接返回、不比对 bytes，
    T_r03_c04 自身条目 2454 vs 实测 2534 滞后 80 字节被漏掉）。非自身行
    的条目 sha256 为 null 同样记 mismatch（该字段不应缺失）。
    """
    tile = Path(rel).parts[0]
    audit_rel = "%s/%s_audit.json" % (tile, tile)
    audit_path = local_dir / audit_rel
    if Path(rel).name == "%s_audit.json" % tile:
        # 本文件就是 _audit.json：实核自身条目的 bytes（sha256 为 null 豁免）。
        if not audit_path.is_file():
            return ("mismatch", "_audit.json 自身缺失：%s" % audit_rel)
        try:
            with open(audit_path, encoding="utf-8") as f:
                audit = json.load(f)
            entries = {e["name"]: e for e in audit.get("files", [])}
        except Exception as e:  # noqa: BLE001
            return ("unreadable", "_audit.json 读/解析失败：%s" % e)
        self_name = "%s_audit.json" % tile
        if self_name not in entries:
            return ("mismatch", "_audit.json files[] 缺自身条目 %s" % self_name)
        ent = entries[self_name]
        actual_size = audit_path.stat().st_size
        problems = []
        if ent.get("bytes") != actual_size:
            problems.append("自身条目 bytes 内嵌 %s ≠ 实测 %s" % (ent.get("bytes"), actual_size))
        if ent.get("sha256") is not None:
            problems.append("自身条目 sha256 应为 null（自指），实为 %s…" % str(ent.get("sha256"))[:12])
        if problems:
            return ("mismatch", "; ".join(problems))
        return ("self_audit_json",
                "自身条目 sha256 为 null（自指）；bytes %s 与实测一致" % actual_size)
    if not audit_path.is_file():
        return ("no_audit_json", "同块 _audit.json 缺失：%s" % audit_rel)
    try:
        with open(audit_path, encoding="utf-8") as f:
            audit = json.load(f)
        entries = {e["name"]: e for e in audit.get("files", [])}
    except Exception as e:  # noqa: BLE001
        return ("unreadable", "_audit.json 读/解析失败：%s" % e)
    name = Path(rel).name
    if name not in entries:
        return ("mismatch", "_audit.json files[] 缺 %s 条目" % name)
    ent = entries[name]
    local_path = local_dir / rel
    actual_size = local_path.stat().st_size
    actual_sha = sha256_of(local_path)
    problems = []
    if ent.get("bytes") != actual_size:
        problems.append("bytes 内嵌 %s ≠ 实测 %s" % (ent.get("bytes"), actual_size))
    if ent.get("sha256") is None:
        problems.append("sha256 未内嵌（非自身行不应为 null）")
    elif ent.get("sha256") != actual_sha:
        problems.append("sha256 内嵌 %s… ≠ 实测 %s…" % (str(ent.get("sha256"))[:12], actual_sha[:12]))
    if problems:
        return ("mismatch", "; ".join(problems))
    return ("ok", "内嵌 bytes/sha256 与实测一致")


def audit_ghost_entries(local_dir):
    """反向核对：各块 _audit.json 的 files[] 有无指向不存在文件的幽灵条目。

    返回 {tile: [ghost_name, ...]}（无幽灵的块不在其中）。只查本地包；
    本地与 Dropbox 双侧一致时，本地无幽灵即双侧无幽灵。
    """
    local_dir = Path(local_dir)
    ghosts = {}
    for audit_path in sorted(local_dir.glob("T_*/*_audit.json")):
        tile = audit_path.parent.name
        try:
            with open(audit_path, encoding="utf-8") as f:
                audit = json.load(f)
            names = [e["name"] for e in audit.get("files", [])]
        except Exception:  # noqa: BLE001 - 读/解析失败已由逐行核对记 unreadable
            continue
        actual = {p.name for p in audit_path.parent.iterdir() if p.is_file()}
        missing = sorted(set(names) - actual)
        if missing:
            ghosts[tile] = missing
    return ghosts


def verify(local_dir, dropbox_dir, manifest):
    """逐文件核验。返回 (rows, summary)。rows 每项一文件；summary 为汇总。"""
    local_dir = Path(local_dir)
    dropbox_dir = Path(dropbox_dir)
    rows = []
    manifest_rels = [m["rel"] for m in manifest]
    manifest_duplicate_rels = sorted({r for r in manifest_rels
                                      if manifest_rels.count(r) > 1})
    for m in manifest:
        rel = m["rel"]
        lp, dp = local_dir / rel, dropbox_dir / rel
        li, di = inspect_file(lp), inspect_file(dp)
        verdicts = []
        if not li["exists"]:
            verdicts.append("local_missing")
        if not di["exists"]:
            verdicts.append("dropbox_missing")
        if li["exists"] and di["exists"]:
            if li["sha256"] != di["sha256"]:
                verdicts.append("sha256_mismatch")
            if li["size"] != di["size"]:
                verdicts.append("size_mismatch")
            if li["size"] != m.get("size"):
                verdicts.append("size_vs_manifest_mismatch")
            if m.get("size") is not None and di["size"] != m.get("size"):
                verdicts.append("dropbox_size_vs_manifest_mismatch")
            if li["kind"] == "png":
                if not li["png_ok"] or not di["png_ok"]:
                    verdicts.append("png_decode_failed")
                elif li["png_size"] != di["png_size"]:
                    verdicts.append("png_size_mismatch")
                elif li["png_mode"] != di["png_mode"]:
                    verdicts.append("png_mode_mismatch")
            if li["kind"] == "json" and not li["json_ok"]:
                verdicts.append("local_json_parse_failed")
            if di["kind"] == "json" and not di["json_ok"]:
                verdicts.append("dropbox_json_parse_failed")
        emb_status, emb_detail = audit_embedded_check(local_dir, rel)
        if emb_status == "mismatch":
            verdicts.append("audit_json_embedded_mismatch")
        row = {
            "rel": rel,
            "manifest_size": m.get("size"),
            "local_size": li["size"], "local_sha256": li["sha256"],
            "dropbox_size": di["size"], "dropbox_sha256": di["sha256"],
            "local_png_ok": li["png_ok"], "dropbox_png_ok": di["png_ok"],
            "local_png_size": li["png_size"], "dropbox_png_size": di["png_size"],
            "local_png_mode": li["png_mode"], "dropbox_png_mode": di["png_mode"],
            "local_json_ok": li["json_ok"], "dropbox_json_ok": di["json_ok"],
            "audit_embedded": emb_status, "audit_embedded_detail": emb_detail,
            "local_error": li["error"], "dropbox_error": di["error"],
            "consistent": not verdicts,
            "verdicts": verdicts,
        }
        rows.append(row)
    # 本地多余文件（不在 Dropbox 清单内）：只列出，不判对错。
    manifest_rels = {m["rel"] for m in manifest}
    local_only = sorted(
        str(p.relative_to(local_dir)) for p in local_dir.rglob("*")
        if p.is_file() and str(p.relative_to(local_dir)) not in manifest_rels)
    # Dropbox 镜像多余文件（在镜像目录内、不在 manifest 内）：记入汇总，
    # 影响退出码。镜像由 manifest 派生下载，故本项只能发现镜像残留文件；
    # Dropbox 上 manifest 漏列文件的真凭据须二次 list_folder 差分（见模块
    # docstring 边界说明）。
    dropbox_only = sorted(
        str(p.relative_to(dropbox_dir)) for p in dropbox_dir.rglob("*")
        if p.is_file() and str(p.relative_to(dropbox_dir)) not in manifest_rels) \
        if dropbox_dir.is_dir() else []
    # 反向幽灵条目：_audit.json 的 files[] 指向不存在的文件时，记在该块
    # _audit.json 自身行上（audit_json_ghost_entry），判不一致。
    ghosts = audit_ghost_entries(local_dir)
    ghost_flat = ["%s/%s" % (t, n) for t in sorted(ghosts) for n in ghosts[t]]
    if ghosts:
        by_rel = {r["rel"]: r for r in rows}
        for tile in ghosts:
            aj_rel = "%s/%s_audit.json" % (tile, tile)
            if aj_rel in by_rel:
                by_rel[aj_rel]["verdicts"].append("audit_json_ghost_entry")
                by_rel[aj_rel]["consistent"] = False
    summary = {
        "total_manifest": len(manifest),
        "consistent": sum(1 for r in rows if r["consistent"]),
        "inconsistent": sum(1 for r in rows if not r["consistent"]),
        "inconsistent_files": [r["rel"] for r in rows if not r["consistent"]],
        "local_only_files": local_only,
        "local_only_count": len(local_only),
        "dropbox_only_files": dropbox_only,
        "dropbox_only_count": len(dropbox_only),
        "manifest_duplicate_rels": manifest_duplicate_rels,
        "audit_ghost_entries": ghost_flat,
        "local_total_bytes": sum(r["local_size"] or 0 for r in rows),
        "dropbox_total_bytes": sum(r["dropbox_size"] or 0 for r in rows),
        "manifest_total_bytes": sum(m.get("size") or 0 for m in manifest),
        "png_files": sum(1 for r in rows if r["rel"].endswith(".png")),
        "png_decode_failed": [r["rel"] for r in rows
                              if r["local_png_ok"] is False or r["dropbox_png_ok"] is False],
        "json_files": sum(1 for r in rows if r["rel"].endswith(".json")),
        "json_parse_failed": [r["rel"] for r in rows
                              if r["local_json_ok"] is False or r["dropbox_json_ok"] is False],
        "audit_embedded_mismatch": [r["rel"] for r in rows
                                    if "audit_json_embedded_mismatch" in r["verdicts"]],
    }
    return rows, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="卡 B：逐文件核验本地包与 Dropbox 包")
    ap.add_argument("--local-dir", required=True)
    ap.add_argument("--dropbox-dir", required=True)
    ap.add_argument("--manifest", required=True,
                    help="Dropbox list_folder 递归结果导出的 manifest JSON（rel/size）")
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--out-json", required=True)
    args = ap.parse_args(argv)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    rows, summary = verify(args.local_dir, args.dropbox_dir, manifest)
    fields = ["rel", "manifest_size", "local_size", "local_sha256",
              "dropbox_size", "dropbox_sha256",
              "local_png_ok", "dropbox_png_ok", "local_png_size", "dropbox_png_size",
              "local_png_mode", "dropbox_png_mode",
              "local_json_ok", "dropbox_json_ok",
              "audit_embedded", "audit_embedded_detail",
              "local_error", "dropbox_error", "consistent", "verdicts"]
    with open(args.out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(r[k], ensure_ascii=False)
                            if isinstance(r[k], (list, dict)) else r[k])
                        for k in fields})
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("total=%d consistent=%d inconsistent=%d local_only=%d dropbox_only=%d"
          % (summary["total_manifest"], summary["consistent"],
             summary["inconsistent"], summary["local_only_count"],
             summary["dropbox_only_count"]))
    if summary["inconsistent_files"]:
        print("inconsistent: %s" % ", ".join(summary["inconsistent_files"]))
    if summary["local_only_files"]:
        print("local_only: %s" % ", ".join(summary["local_only_files"]))
    if summary["dropbox_only_files"]:
        print("dropbox_only: %s" % ", ".join(summary["dropbox_only_files"]))
    if summary["audit_ghost_entries"]:
        print("audit_ghost: %s" % ", ".join(summary["audit_ghost_entries"]))
    return 0 if (summary["inconsistent"] == 0
                 and summary["dropbox_only_count"] == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
