# -*- coding: utf-8 -*-
"""拼接输入逐块可用性门禁（2026-12-05，GPT 方案审核 P1-1）。

对 manifest 65 块逐块实查六项（GPT P1-1）：
1. channel_fix JSON 存在且可解析；
2. 骨架 PNG 存在非空，且文件名时间戳与 JSON run_id 对应；
3. tile bbox：boundary_continuation.tile_bbox_drawing 与
   manifest bbox_drawing 一致；
4. 输入/代码/配置溯源齐全（provenance 含输入哈希、代码完整
   SHA、配置快照哈希）；input geometry 路径/哈希字段缺失或
   为空=incomplete、文件不存在=blocked、哈希不符=blocked
   （GPT 第二轮复审 P1-01，2026-12-06）；顶层 code_version
   与 provenance.code_version_full_sha 必须严格相等（生产端
   同一变量写入），不一致=blocked（P1-02）；
5. boundary_continuation 必需字段（6 项）与 channels/clip_eyelet_nodes
   等 schema 字段齐全；
6. 版本一致：code_version 与本批冻结版本（65 块众数）一致，
   不一致记 version_mismatch（旧新混跑阻断，须重跑）。

输出 qa/stitch_pilot/stitch_eligibility_manifest.json：
每块 status=eligible/blocked/incomplete/version_mismatch+原因。
只有 eligible 可进拼接（扩围前门禁）。另记当前代码 HEAD：
与冻结版本不同时 rerun_required=true（GPT 顺序第 2 步重跑
基线块，见 docs/下一步方案_拼接扩围与统一管线_20261205.md）。

用法：python3 code/stitch_eligibility.py（项目根目录运行）
"""
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "qa" / "tiles" / "manifest.json"
OUT = ROOT / "qa" / "stitch_pilot" / "stitch_eligibility_manifest.json"

BC_REQUIRED = ["tile_bbox_drawing", "px_to_drawing_transform",
               "boundary_crossings", "boundary_near_segments",
               "boundary_near_nodes", "overlap_objects"]
JSON_REQUIRED = ["run_id", "code_version", "config_snapshot",
                 "provenance", "channels", "clip_eyelet_nodes",
                 "skeleton_final_png", "boundary_continuation"]
PROV_REQUIRED = ["code_version_full_sha", "input_geom_sha256",
                 "config_snapshot_sha256", "outputs"]


def sha256_file(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def current_head():
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT),
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None


def check_tile(entry, frozen_version):
    tid = entry["tile_id"]
    reasons = []
    status = "eligible"
    sj = (entry.get("stats") or {}).get("source_json")
    info = {"tile_id": tid, "source_json": sj}
    if not sj:
        return {**info, "status": "incomplete",
                "reasons": ["manifest 无 source_json"]}
    jp = ROOT / sj
    if not jp.is_file():
        return {**info, "status": "blocked",
                "reasons": ["channel_fix JSON 不存在"]}
    try:
        d = json.loads(jp.read_text(encoding="utf-8"))
    except Exception as e:
        return {**info, "status": "blocked",
                "reasons": [f"channel_fix JSON 不可解析: {e}"]}
    info["run_id"] = d.get("run_id")
    info["code_version"] = d.get("code_version")
    info["json_sha256"] = sha256_file(jp)
    missing = [k for k in JSON_REQUIRED if k not in d]
    if missing:
        status = "incomplete"
        reasons.append(f"JSON 缺字段: {missing}")
    # 顶层字符串字段值为空同样不算通过（双查整改 2026-12-06：
    # code_version="" 时交叉校验会跳过、frozen=None 时曾真放行）
    empty_top = [k for k in ("run_id", "code_version",
                             "skeleton_final_png")
                 if k in d and (not isinstance(d[k], str) or not d[k])]
    if empty_top:
        if status == "eligible":
            status = "incomplete"
        reasons.append(f"JSON 字段值为空或非字符串: {empty_top}")
    bc = d.get("boundary_continuation") or {}
    bc_missing = [k for k in BC_REQUIRED if k not in bc]
    if bc_missing:
        status = "incomplete"
        reasons.append(f"boundary_continuation 缺字段: {bc_missing}")
    if bc.get("tile_bbox_drawing") != entry.get("bbox_drawing"):
        status = "blocked"
        reasons.append("tile bbox 与 manifest 不一致: "
                       f"{bc.get('tile_bbox_drawing')} vs "
                       f"{entry.get('bbox_drawing')}")
    prov = d.get("provenance") or {}
    prov_missing = [k for k in PROV_REQUIRED
                    if k not in prov or prov[k] in (None, "")
                    or (k != "outputs"
                        and not isinstance(prov[k], str))]
    if prov_missing:
        if status == "eligible":
            status = "incomplete"
        reasons.append(f"provenance 缺字段或值为空: {prov_missing}")
    # 版本字段交叉校验（GPT 第二轮复审 P1-02）：生产端
    # run_channel_fix.py 同一变量 code_version 同时写入顶层
    # code_version 与 provenance.code_version_full_sha，两者必须
    # 严格相等；不一致说明产物被篡改或混版，blocked。
    cv_top = d.get("code_version")
    cv_prov = prov.get("code_version_full_sha")
    if cv_top and cv_prov and cv_top != cv_prov:
        status = "blocked"
        reasons.append(f"code_version 与 provenance."
                       f"code_version_full_sha 不一致: "
                       f"{cv_top} vs {cv_prov}")
    # 坐标变换与 bbox 一致性（审查 2026-12-05 🟡-2：不只查存在）
    tr = bc.get("px_to_drawing_transform") or {}
    bb = entry.get("bbox_drawing") or [None] * 4
    ppu = tr.get("px_per_unit")
    if tr.get("origin_drawing") != [bb[0], bb[3]] or not ppu \
            or tr.get("image_size_px") != [int((bb[2] - bb[0]) * ppu),
                                           int((bb[3] - bb[1]) * ppu)]:
        status = "blocked"
        reasons.append(f"px_to_drawing_transform 与 bbox 不一致: {tr}")
    # 哈希重算（审查 🟡-3：不只查字段存在）
    snap = d.get("config_snapshot")
    if snap is not None and prov.get("config_snapshot_sha256"):
        calc = hashlib.sha256(json.dumps(
            snap, sort_keys=True).encode("utf-8")).hexdigest()
        if calc != prov["config_snapshot_sha256"]:
            status = "blocked"
            reasons.append("config_snapshot_sha256 重算不符")
    # input geometry 门禁（GPT 第二轮复审 P1-01）：分支完整，
    # 口径固定为——路径/哈希字段缺失或为空=incomplete；
    # 文件不存在或不是普通文件=blocked；哈希不符=blocked；
    # 文件存在且哈希重算一致才通过。不得因缺失跳过校验放行。
    geom_path = prov.get("input_geom_path")
    geom_sha = prov.get("input_geom_sha256")
    if not isinstance(geom_path, str) or not geom_path:
        if status == "eligible":
            status = "incomplete"
        reasons.append("input_geom_path 缺失、为空或非字符串")
        geom_path = ""
    if not isinstance(geom_sha, str) or not geom_sha:
        if status == "eligible":
            status = "incomplete"
        reasons.append("input_geom_sha256 缺失、为空或非字符串")
        geom_sha = ""
    if geom_path and geom_sha:
        gp = Path(geom_path)
        if not gp.is_absolute():
            gp = ROOT / geom_path
        # 纵深防御（双查 Gimi REV-02）：解析后必须在项目根内，
        # 挡 ../ 穿越与软链指向项目外（真实数据 65/65 在根内）
        try:
            inside = gp.resolve().is_relative_to(ROOT.resolve())
        except Exception:
            inside = False
        if not inside:
            status = "blocked"
            reasons.append(f"input_geom_path 解析后不在项目根内: "
                           f"{geom_path}")
        elif not gp.is_file():
            status = "blocked"
            reasons.append(f"input_geom_path 文件不存在或非普通文件: "
                           f"{geom_path}")
        elif sha256_file(gp) != geom_sha.lower():
            status = "blocked"
            reasons.append("input_geom_sha256 重算不符")
    for o in prov.get("outputs") or []:
        if not isinstance(o, dict) or not isinstance(o.get("path"), str):
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 项畸形（非对象或 path 非字符串）: {o!r}")
            continue
        op = ROOT / o["path"]
        if not op.is_file():
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 文件缺失: {o.get('path')}")
        elif not isinstance(o.get("sha256"), str) or not o["sha256"]:
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 哈希字段缺失或为空: {o.get('path')}")
        elif sha256_file(op) != o["sha256"].lower():
            status = "blocked"
            reasons.append(f"outputs 哈希不符: {o.get('path')}")
    skel_name = d.get("skeleton_final_png") or ""
    skel = jp.parent / skel_name
    if not skel_name or not skel.is_file() or skel.stat().st_size == 0:
        status = "blocked"
        reasons.append("骨架 PNG 不存在或为空")
    else:
        info["skeleton_png"] = str(skel.relative_to(ROOT))
        info["skeleton_sha256"] = sha256_file(skel)
        ts = (d.get("run_id") or "").replace("channel_fix_", "")
        if ts and ts not in skel_name:
            status = "blocked"
            reasons.append("骨架 PNG 时间戳与 run_id 不对应")
    if frozen_version and d.get("code_version") != frozen_version:
        if status == "eligible":
            status = "version_mismatch"
        reasons.append(f"code_version {d.get('code_version')} "
                       f"!= 本批冻结版本 {frozen_version}，须重跑")
    return {**info, "status": status, "reasons": reasons}


def main():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    tiles = m["tiles"]
    versions = Counter()
    for t in tiles:
        sj = (t.get("stats") or {}).get("source_json")
        if sj and (ROOT / sj).is_file():
            try:
                versions[json.loads((ROOT / sj).read_text(
                    encoding="utf-8")).get("code_version")] += 1
            except Exception:
                pass
    frozen = versions.most_common(1)[0][0] if versions else None
    results = []
    for t in tiles:
        try:
            results.append(check_tile(t, frozen))
        except Exception as e:  # 单块畸形不得拖垮整批清单
            results.append({
                "tile_id": t.get("tile_id"),
                "source_json": (t.get("stats") or {}).get("source_json"),
                "status": "blocked",
                "reasons": [f"门禁检查异常: {type(e).__name__}: {e}"]})
    counts = Counter(r["status"] for r in results)
    head = current_head()
    out = {
        "kind": "stitch_eligibility_manifest",
        "generated_by": "code/stitch_eligibility.py",
        "source_manifest": "qa/tiles/manifest.json",
        "frozen_code_version": frozen,
        "code_version_distribution": dict(versions),
        "current_head_sha": head,
        "rerun_required": (head != frozen) if (head and frozen) else None,
        "rerun_note": "当前代码 HEAD 与本批冻结版本不同：65 块扩围"
                      "拼接前须按 GPT 顺序第 2 步重跑基线块并重新"
                      "生成本清单（旧产物不与新代码混跑）。",
        "counts": dict(counts),
        "tiles": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("counts:", dict(counts))
    print("frozen:", frozen, "head:", head,
          "rerun_required:", out["rerun_required"])
    for r in results:
        if r["status"] != "eligible":
            print(r["tile_id"], r["status"], r["reasons"])
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
