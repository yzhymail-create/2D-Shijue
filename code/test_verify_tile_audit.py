# -*- coding: utf-8 -*-
"""卡 B 核验脚本 verify_tile_audit.py 的单元测试（2026-12-13）。

只用临时目录假数据（PIL 现场生成小 PNG、假 _audit.json、假 manifest），
不读真实图块包、不联网、不调 Dropbox。
用法：python3 code/test_verify_tile_audit.py（项目根目录运行）
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image

import verify_tile_audit as vta

N_PASS = 0
FAIL = []


def ok(cond, msg):
    global N_PASS
    if cond:
        N_PASS += 1
        print("PASS", msg)
    else:
        FAIL.append(msg)
        print("FAIL", msg)


def _png(path, size=(16, 12), color=(200, 30, 40)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def _write_audit_json(tile_dir, tile, png_specs):
    """png_specs: [(name, bytes, sha256), ...]；audit.json 自身条目 sha256 记 null。

    自身条目 bytes 须等于文件实际大小：循环写直到定点（数字位数变化会
    改变文件长度），否则新版自指实核会把夹具本身判为 stale。
    """
    import hashlib
    files = []
    for name, size, sha in png_specs:
        files.append({"name": name, "bytes": size, "sha256": sha})
    files.append({"name": "%s_audit.json" % tile, "bytes": 0, "sha256": None})
    data = {"tile": tile, "files": files}
    while True:
        raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
        if files[-1]["bytes"] == len(raw):
            break
        files[-1]["bytes"] = len(raw)
    (tile_dir / ("%s_audit.json" % tile)).write_bytes(raw)
    return data


def _rewrite_audit_json(path, mutate):
    """改写 _audit.json 后把自身条目 bytes 修到与新文件大小一致（定点循环）。"""
    aj = json.loads(path.read_text(encoding="utf-8"))
    mutate(aj)
    self_name = path.name
    while True:
        raw = json.dumps(aj, ensure_ascii=False, indent=1).encode("utf-8")
        ent = next(e for e in aj["files"] if e["name"] == self_name)
        if ent["bytes"] == len(raw):
            break
        ent["bytes"] = len(raw)
    path.write_bytes(raw)
    return aj


def _manifest(entries):
    return [{"rel": rel, "size": size} for rel, size in entries]


def _sha(p):
    return vta.sha256_of(Path(p))


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    local, dbx = td / "local", td / "dropbox"
    # --- 夹具：1 块 3 文件 + 根 README ---
    tile = "T_r00_c00"
    (local / tile).mkdir(parents=True)
    (dbx / tile).mkdir(parents=True)
    _png(local / tile / (tile + "_orig.png"), (16, 12))
    _png(local / tile / (tile + "_overlay.png"), (16, 12), (30, 200, 40))
    specs = []
    for name in (tile + "_orig.png", tile + "_overlay.png"):
        p = local / tile / name
        specs.append((name, p.stat().st_size, _sha(p)))
    _write_audit_json(local / tile, tile, specs)
    (local / "README.md").write_text("# pkg\n", encoding="utf-8")
    # Dropbox 镜像：逐字节复制
    import shutil
    for p in local.rglob("*"):
        if p.is_file():
            rel = p.relative_to(local)
            (dbx / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dbx / rel)
    entries = [(str(p.relative_to(local)), p.stat().st_size)
               for p in sorted(local.rglob("*")) if p.is_file()]
    man = _manifest(entries)
    rows, summary = vta.verify(str(local), str(dbx), man)
    ok(summary["total_manifest"] == 4, "全一致夹具：总数 4（2 PNG + audit.json + README）")
    ok(summary["consistent"] == 4 and summary["inconsistent"] == 0,
       "全一致夹具：4/4 一致、0 不一致")
    ok(summary["local_only_count"] == 0, "全一致夹具：无本地多余文件")
    ok(summary["png_decode_failed"] == [] and summary["json_parse_failed"] == [],
       "全一致夹具：PNG 全解码、JSON 全解析")
    ok(summary["audit_embedded_mismatch"] == [],
       "全一致夹具：_audit.json 内嵌 bytes/sha256 全对得上")
    row_png = next(r for r in rows if r["rel"].endswith("_orig.png"))
    ok(row_png["local_png_size"] == [16, 12] and row_png["dropbox_png_size"] == [16, 12],
       "PNG 尺寸双侧记录 16x12")
    ok(row_png["audit_embedded"] == "ok", "PNG 行内嵌核对 ok")

    # --- 改一个 Dropbox 副本：SHA 与尺寸双双不同，应检出 ---
    (dbx / tile / (tile + "_overlay.png")).write_bytes(b"not a png at all")
    rows2, summary2 = vta.verify(str(local), str(dbx), man)
    ok(summary2["inconsistent"] == 1, "改 1 个 Dropbox 文件：只检出 1 个不一致")
    bad = next(r for r in rows2 if not r["consistent"])
    ok(bad["rel"] == tile + "/" + tile + "_overlay.png", "检出文件即被改的 overlay")
    ok("sha256_mismatch" in bad["verdicts"] and "size_mismatch" in bad["verdicts"],
       "改后文件同时记 sha256_mismatch 与 size_mismatch")
    ok("png_decode_failed" in bad["verdicts"], "改后文件记 png_decode_failed")
    ok(summary2["png_decode_failed"] == [bad["rel"]], "汇总列出解码失败文件")

    # --- 删一个本地文件：记 local_missing ---
    (local / "README.md").unlink()
    rows3, summary3 = vta.verify(str(local), str(dbx), man)
    bad3 = [r for r in rows3 if not r["consistent"]]
    ok(any(r["rel"] == "README.md" and "local_missing" in r["verdicts"] for r in bad3),
       "删本地 README：记 local_missing")

    # --- 内嵌 sha256 写错：audit_embedded_mismatch ---
    (dbx / tile / (tile + "_overlay.png")).write_bytes(
        (local / tile / (tile + "_overlay.png")).read_bytes())
    (local / "README.md").write_text("# pkg\n", encoding="utf-8")
    import shutil as _sh
    _sh.copyfile(local / "README.md", dbx / "README.md")
    aj = json.loads((local / tile / (tile + "_audit.json")).read_text(encoding="utf-8"))
    aj["files"][0]["sha256"] = "0" * 64
    (local / tile / (tile + "_audit.json")).write_text(
        json.dumps(aj, ensure_ascii=False, indent=1), encoding="utf-8")
    _sh.copyfile(local / tile / (tile + "_audit.json"),
                 dbx / tile / (tile + "_audit.json"))
    man2 = _manifest([(str(p.relative_to(local)), p.stat().st_size)
                      for p in sorted(local.rglob("*")) if p.is_file()])
    rows4, summary4 = vta.verify(str(local), str(dbx), man2)
    ok(summary4["audit_embedded_mismatch"] == [tile + "/" + tile + "_orig.png"],
       "内嵌 sha256 写错：audit_embedded_mismatch 只列 orig 行")
    ok(summary4["inconsistent"] == 1, "内嵌写错只影响内嵌核对、不影响双侧一致计数之外的项")

    # --- 本地多余文件只列出、不计入不一致 ---
    (local / "extra_local_only.txt").write_text("x", encoding="utf-8")
    rows5, summary5 = vta.verify(str(local), str(dbx), man2)
    ok(summary5["local_only_files"] == ["extra_local_only.txt"],
       "本地多余文件列入 local_only_files")
    ok(summary5["inconsistent"] == 1, "本地多余文件不计入不一致数")

    # --- audit.json 自身条目 sha256=null 时自身行记 self_audit_json（bytes 已实核），不判错 ---
    row_aj = next(r for r in rows5 if r["rel"].endswith("_audit.json"))
    ok(row_aj["audit_embedded"] == "self_audit_json",
       "_audit.json 自身行记 self_audit_json（内嵌核对见同块 PNG 行）")

with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    local, dbx = td / "local", td / "dropbox"
    # --- 夹具 2：1 块 3 文件 + 根 README（双查红 1/黄 1/白 1 新用例）---
    tile = "T_r00_c00"
    (local / tile).mkdir(parents=True)
    (dbx / tile).mkdir(parents=True)
    _png(local / tile / (tile + "_orig.png"), (16, 12))
    _png(local / tile / (tile + "_overlay.png"), (16, 12), (30, 200, 40))
    specs = []
    for name in (tile + "_orig.png", tile + "_overlay.png"):
        p = local / tile / name
        specs.append((name, p.stat().st_size, _sha(p)))
    _write_audit_json(local / tile, tile, specs)
    (local / "README.md").write_text("# pkg\n", encoding="utf-8")
    import shutil
    for p in local.rglob("*"):
        if p.is_file():
            rel = p.relative_to(local)
            (dbx / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dbx / rel)
    man = _manifest([(str(p.relative_to(local)), p.stat().st_size)
                     for p in sorted(local.rglob("*")) if p.is_file()])
    aj_path = local / tile / (tile + "_audit.json")
    aj_rel = tile + "/" + tile + "_audit.json"

    def _rows():
        return vta.verify(str(local), str(dbx), man)

    rows, summary = _rows()
    ok(summary["consistent"] == 4 and summary["inconsistent"] == 0,
       "夹具 2 基线：4/4 一致")
    ok(summary["audit_ghost_entries"] == [],
       "夹具 2 基线：无幽灵条目")
    ok(summary["dropbox_only_files"] == [] and summary["manifest_duplicate_rels"] == [],
       "夹具 2 基线：Dropbox 无多余文件、manifest 无重复 rel")

    # --- 红 1：自指条目 bytes 写错 1 字节即检出 ---
    _rewrite_audit_json(aj_path, lambda a: a["files"][-1].update(
        {"bytes": a["files"][-1]["bytes"] - 1}))
    # _rewrite_audit_json 会把 bytes 修回定点，改用直接写保留错误值：
    aj = json.loads(aj_path.read_text(encoding="utf-8"))
    aj["files"][-1]["bytes"] -= 1
    aj_path.write_text(json.dumps(aj, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copyfile(aj_path, dbx / aj_rel)
    rows, summary = _rows()
    bad = next(r for r in rows if r["rel"] == aj_rel)
    ok(bad["audit_embedded"] == "mismatch",
       "自指 bytes 少 1：自身行记 mismatch")
    ok("audit_json_embedded_mismatch" in bad["verdicts"],
       "自指 bytes 少 1：记 audit_json_embedded_mismatch")
    ok(summary["audit_embedded_mismatch"] == [aj_rel],
       "自指 bytes 少 1：汇总只列该行")

    # --- 红 1：自指条目 sha256 非 null 即检出 ---
    _rewrite_audit_json(aj_path, lambda a: a["files"][-1].update(
        {"sha256": "a" * 64}))
    shutil.copyfile(aj_path, dbx / aj_rel)
    rows, summary = _rows()
    bad = next(r for r in rows if r["rel"] == aj_rel)
    ok(bad["audit_embedded"] == "mismatch",
       "自指 sha256 非 null：自身行记 mismatch")

    # --- 白 1：files[] 幽灵条目即检出 ---
    _rewrite_audit_json(aj_path, lambda a: (
        a["files"][-1].update({"sha256": None}),
        a["files"].append({"name": "ghost.png", "bytes": 1, "sha256": "0" * 64})))
    shutil.copyfile(aj_path, dbx / aj_rel)
    rows, summary = _rows()
    ok(summary["audit_ghost_entries"] == [tile + "/ghost.png"],
       "幽灵条目 ghost.png 列入 audit_ghost_entries")
    bad = next(r for r in rows if r["rel"] == aj_rel)
    ok("audit_json_ghost_entry" in bad["verdicts"] and not bad["consistent"],
       "幽灵条目记在 _audit.json 自身行并判不一致")

    # --- 黄 1：PNG 模式双侧不一致即检出 ---
    _rewrite_audit_json(aj_path, lambda a: a["files"].pop())
    shutil.copyfile(aj_path, dbx / aj_rel)
    Image.new("RGBA", (16, 12), (30, 200, 40, 255)).save(
        dbx / tile / (tile + "_overlay.png"))
    rows, summary = _rows()
    bad = next(r for r in rows if r["rel"].endswith("_overlay.png"))
    ok("png_mode_mismatch" in bad["verdicts"],
       "PNG 模式 RGB vs RGBA：记 png_mode_mismatch")
    Image.new("RGB", (16, 12), (30, 200, 40)).save(
        dbx / tile / (tile + "_overlay.png"))

    # --- 黄 1：Dropbox 字节数 vs manifest 不一致即检出 ---
    (dbx / "README.md").write_bytes(b"# pkg\nX")
    rows, summary = _rows()
    bad = next(r for r in rows if r["rel"] == "README.md")
    ok("dropbox_size_vs_manifest_mismatch" in bad["verdicts"],
       "Dropbox README 多 1 字节：记 dropbox_size_vs_manifest_mismatch")
    shutil.copyfile(local / "README.md", dbx / "README.md")

    # --- 黄 1：Dropbox 镜像多余文件列入汇总且主程序退出码为 1 ---
    (dbx / "stale_extra.txt").write_text("stale", encoding="utf-8")
    rows, summary = _rows()
    ok(summary["dropbox_only_files"] == ["stale_extra.txt"],
       "Dropbox 多余文件列入 dropbox_only_files")
    man_path = td / "man.json"
    man_path.write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    rc = vta.main(["--local-dir", str(local), "--dropbox-dir", str(dbx),
                   "--manifest", str(man_path),
                   "--out-csv", str(td / "out.csv"),
                   "--out-json", str(td / "out.json")])
    ok(rc == 1, "Dropbox 有多余文件：主程序退出码 1")

print("\n%d PASS, %d FAIL" % (N_PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
