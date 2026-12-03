# -*- coding: utf-8 -*-
"""运行溯源校验（GPT 第三轮复核 §5）。

逐份查 qa/**/channel_fix_*.json 的 code_version 可解析性：
- 40 位完整 SHA 且本地 git 可解析（git cat-file -e <sha>^{commit}）
  或在 docs/提交映射表_本地远程.md 的映射里 → verified；
- 短 SHA / unknown / 不可解析 → legacy/unverified（历史运行，
  不回填伪装，GPT §5.5）。
新运行（2026-12-03 复核整改后）还应带 provenance 字段（输入/
配置哈希、命令、依赖版本、起止时间、退出码、输出清单哈希），
缺字段一并报。

输出：打印汇总 + 写 docs/运行溯源校验_20261203.json。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 check_provenance.py
"""
import glob
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAPPING_DOC = ROOT / "docs" / "提交映射表_本地远程.md"


def resolvable(sha):
    r = subprocess.run(
        ["git", "-C", str(ROOT), "cat-file", "-e", sha + "^{commit}"],
        capture_output=True, timeout=10)
    return r.returncode == 0


def main():
    mapping_text = MAPPING_DOC.read_text(encoding="utf-8") \
        if MAPPING_DOC.exists() else ""
    rows = []
    for f in sorted(glob.glob(str(ROOT / "qa" / "**" / "channel_fix_*.json"),
                              recursive=True)):
        p = Path(f)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            rows.append({"path": str(p.relative_to(ROOT)),
                         "status": "unreadable", "detail": str(e)})
            continue
        cv = d.get("code_version", "")
        prov = d.get("provenance") or {}
        full = prov.get("code_version_full_sha", cv)
        is_full = isinstance(full, str) and len(full) == 40 and \
            all(c in "0123456789abcdef" for c in full)
        if is_full and (resolvable(full) or full in mapping_text):
            status = "verified"
            detail = "完整 SHA 可解析" + (
                "（含映射表）" if full in mapping_text else "")
        elif is_full:
            status = "legacy/unverified"
            detail = "完整 SHA 但本地不可解析且不在映射表"
        else:
            status = "legacy/unverified"
            detail = "code_version 非完整 SHA（%r），历史运行" % cv
        missing = [k for k in ("input_geom_sha256", "config_py_sha256",
                               "config_snapshot_sha256", "command",
                               "python_version", "deps", "started_at",
                               "finished_at", "exit_code", "outputs")
                   if k not in prov]
        rows.append({"path": str(p.relative_to(ROOT)),
                     "tile": d.get("tile"), "run_id": d.get("run_id"),
                     "code_version": cv, "status": status,
                     "detail": detail,
                     "provenance_missing": missing})
    out = {"checked": len(rows),
           "verified": sum(1 for r in rows if r["status"] == "verified"),
           "legacy_unverified": sum(
               1 for r in rows if r["status"] == "legacy/unverified"),
           "rows": rows}
    out_path = ROOT / "docs" / "运行溯源校验_20261203.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print("共 %d 份：verified %d，legacy/unverified %d"
          % (out["checked"], out["verified"], out["legacy_unverified"]))
    for r in rows:
        if r["status"] != "verified" or r.get("provenance_missing"):
            print("  %s %s %s 缺字段=%s" % (
                r["status"], r["path"], r.get("detail", ""),
                r.get("provenance_missing")))
    print("记录:", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
