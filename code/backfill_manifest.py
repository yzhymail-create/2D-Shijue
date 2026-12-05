# -*- coding: utf-8 -*-
"""manifest 状态机回填（GPT R54 复审 P1-4，2026-12-05）。

把 qa/tiles/manifest.json 与 qa/tiles_offset/manifest.json 的
每块状态从单一 status 补为分阶段状态：
  render_status / recognition_status / continuation_status /
  review_status，status 为汇总态
  pending/rendered/recognized/partial/failed/reviewed。
证据来源（只读产物，不重跑识别）：
  - images 路径存在 → rendered；
  - qa/work_<tile>/channel_fix_*.json（取最新）→ recognized，
    stats 回写 counts_after/区数/节点数，boundary_continuation
    摘要同步；产物不全（缺骨架 PNG 等）→ partial；
  - qa/tiles/<tile>/params.json+stats.json（旧分块识别链）→
    recognized，stats 沿用 manifest 既有 stats；
  - error 字段存在 → failed。
stats 仍为 null 时写 stats_missing_reason 说明原因。
用法：python3 backfill_manifest.py [--check-only]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config

MANIFESTS = [config.QA_DIR / "tiles" / "manifest.json",
             config.QA_DIR / "tiles_offset" / "manifest.json"]


def latest_channel_fix(tid):
    fs = sorted((config.QA_DIR / ("work_%s" % tid))
                .glob("channel_fix_*.json"))
    if not fs:
        return None, None
    return json.loads(fs[-1].read_text(encoding="utf-8")), fs[-1]


def channel_stats(d, jf):
    zstat = {}
    for zr in d.get("channels", []):
        zstat[zr["status"]] = zstat.get(zr["status"], 0) + 1
    c = d.get("counts_after", {})
    return {
        "run_id": d.get("run_id"),
        "skeleton_px": c.get("skeleton_px"),
        "foreground_px": c.get("foreground_px"),
        "endpoints_deg1": c.get("endpoints_deg1"),
        "junction_px_deg3": c.get("junction_px_deg3"),
        "n_clip_zones": len(d.get("channels", [])),
        "n_eyelet_nodes": len(d.get("clip_eyelet_nodes", [])),
        "zone_status_counts": zstat,
        "source_json": "qa/work_%s/%s" % (d.get("tile"), jf.name),
        "source_chain": "run_channel_fix",
    }


def backfill_tile(t):
    tid = t["tile_id"]
    imgs = t.get("images") or {}
    rendered = bool(imgs.get("full")) and Path(imgs["full"]).exists()
    t["render_status"] = "rendered" if rendered else "pending"
    t.setdefault("review_status", "not_reviewed")
    if t.get("error"):
        t["recognition_status"] = "failed"
        t["continuation_status"] = "pending"
        t["status"] = "failed"
        if not t.get("stats"):
            t["stats_missing_reason"] = "识别失败：%s" % t["error"]
        return t
    d, jf = latest_channel_fix(tid)
    old_params = (config.QA_DIR / "tiles" / tid / "params.json").exists()
    if d is not None:
        skel = config.QA_DIR / ("work_%s" % tid) / d.get(
            "skeleton_final_png", "")
        complete = skel.exists() and "boundary_continuation" in d
        cs = channel_stats(d, jf)
        if t.get("stats") and t["stats"].get("source_chain") != \
                "run_channel_fix":
            # 旧分块识别 stats 保留，通道恢复 stats 并列存放
            t["stats"] = dict(t["stats"])
            t["stats"]["channel_fix"] = cs
        else:
            t["stats"] = cs
        t.pop("stats_missing_reason", None)
        t["recognition_status"] = "recognized" if complete else "partial"
        t["continuation_status"] = (
            "recorded" if "boundary_continuation" in d else "pending")
        if "boundary_continuation" in d:
            bc = d["boundary_continuation"]
            prev = (t.get("boundary_continuation") or {})
            t["boundary_continuation"] = {
                "run_id": d.get("run_id"),
                "json": cs["source_json"],
                "skeleton_png": "qa/work_%s/%s" % (
                    tid, d.get("skeleton_final_png", "")),
                "n_crossings": len(bc.get("boundary_crossings", [])),
                "n_boundary_segments": len(
                    bc.get("boundary_near_segments", [])),
                "n_boundary_nodes": len(
                    bc.get("boundary_near_nodes", [])),
                "n_overlap_objects": len(bc.get("overlap_objects", [])),
                "recorded_at": prev.get("recorded_at"),
            }
        else:
            # R53 之前的旧运行无接续数据：不伪造摘要，状态 partial
            t.pop("boundary_continuation", None)
            t["partial_reason"] = (
                "最新 channel_fix 运行 %s 为 R53 之前版本，"
                "无 boundary_continuation/最终骨架 PNG"
                % d.get("run_id"))
        t["status"] = ("recognized" if complete else "partial")
    elif old_params:
        t["recognition_status"] = "recognized"
        t["continuation_status"] = (
            "recorded" if "boundary_continuation" in t else "pending")
        if not t.get("stats"):
            t["stats_missing_reason"] = (
                "旧分块识别链 params.json 存在但 manifest stats 缺失")
        t["status"] = "recognized"
    elif rendered:
        t["recognition_status"] = "pending"
        t["continuation_status"] = "pending"
        t["status"] = "rendered"
        if not t.get("stats"):
            t["stats_missing_reason"] = "已渲染、尚未识别"
    else:
        t["recognition_status"] = "pending"
        t["continuation_status"] = "pending"
        t["status"] = "pending"
        if not t.get("stats"):
            t["stats_missing_reason"] = "尚未渲染/识别"
    if t.get("review_status") == "reviewed" and \
            t["status"] == "recognized":
        t["status"] = "reviewed"
    return t


def main():
    check_only = "--check-only" in sys.argv
    for mp in MANIFESTS:
        man = json.loads(mp.read_text(encoding="utf-8"))
        for t in man["tiles"]:
            backfill_tile(t)
        man["status_machine"] = {
            "states": ["pending", "rendered", "recognized",
                       "partial", "failed", "reviewed"],
            "stage_fields": ["render_status", "recognition_status",
                             "continuation_status", "review_status"],
            "note": "GPT R54 复审 P1-4（2026-12-05）：status 为"
                    "汇总态，分阶段状态以 stage_fields 为准；"
                    "stats 为 null 时必有 stats_missing_reason。",
        }
        from collections import Counter
        print(mp.name, dict(Counter(t["status"]
                                     for t in man["tiles"])))
        if not check_only:
            mp.write_text(json.dumps(man, ensure_ascii=False,
                                     indent=1), encoding="utf-8")
            print("  -> written", mp)


if __name__ == "__main__":
    main()
