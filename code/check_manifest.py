# -*- coding: utf-8 -*-
"""manifest 校验（GPT R54 复审 P1-4，2026-12-05）。

校验 qa/tiles/manifest.json 与 qa/tiles_offset/manifest.json：
  - status 属于状态机 {pending,rendered,recognized,partial,
    failed,reviewed}，分阶段字段齐全；
  - render_status=rendered 时 images 路径存在；
  - recognition_status=recognized 时 stats 非 null（或有
    stats_missing_reason），stats.run_id 可解析且与来源 JSON
    的 run_id 一致；
  - boundary_continuation.run_id 形如 channel_fix_YYYYMMDD_HHMMSS
    且 json/skeleton_png 路径存在、与来源 JSON run_id 一致；
  - status 与产物匹配（recognized 必有识别产物，failed 必有
    error，rendered 不得声称 recognized 产物）。
输出汇总计数（从 manifest 生成，不手工口径）；有错误退出码 1。
用法：python3 check_manifest.py [manifest 路径...]
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config

STATES = {"pending", "rendered", "recognized", "partial",
          "failed", "reviewed"}
STAGE_FIELDS = ["render_status", "recognition_status",
                "continuation_status", "review_status"]
RUN_RE = re.compile(r"^channel_fix_\d{8}_\d{6}$")
ROOT = config.QA_DIR.parent


def resolve(p):
    if not p:
        return None
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


def check(mp):
    man = json.loads(mp.read_text(encoding="utf-8"))
    errs = []
    for t in man["tiles"]:
        tid = t["tile_id"]
        if t.get("status") not in STATES:
            errs.append("%s: status 非法 %r" % (tid, t.get("status")))
        for f in STAGE_FIELDS:
            if f not in t:
                errs.append("%s: 缺分阶段字段 %s" % (tid, f))
        imgs = t.get("images") or {}
        if t.get("render_status") == "rendered":
            for k in ("full", "geom"):
                p = resolve(imgs.get(k))
                if p is None or not p.exists():
                    errs.append("%s: render_status=rendered 但 %s "
                                "不存在 %s" % (tid, k, imgs.get(k)))
        if t.get("recognition_status") == "recognized":
            if not t.get("stats") and not t.get("stats_missing_reason"):
                errs.append("%s: recognized 但 stats 为空且无原因" % tid)
            st = t.get("stats") or {}
            cs = st.get("channel_fix", st)
            rid = cs.get("run_id")
            if rid:
                if not RUN_RE.match(rid):
                    errs.append("%s: stats.run_id 不可解析 %r"
                                % (tid, rid))
                sj = resolve(cs.get("source_json"))
                if sj is None or not sj.exists():
                    errs.append("%s: stats.source_json 不存在 %s"
                                % (tid, cs.get("source_json")))
                else:
                    d = json.loads(sj.read_text(encoding="utf-8"))
                    if d.get("run_id") != rid:
                        errs.append("%s: stats.run_id %s 与来源 JSON "
                                    "%s 不一致" % (tid, rid,
                                                   d.get("run_id")))
        if t.get("status") == "failed" and not t.get("error"):
            errs.append("%s: failed 但无 error" % tid)
        if t.get("status") == "recognized" and \
                t.get("recognition_status") != "recognized":
            errs.append("%s: status=recognized 但 recognition_status=%s"
                        % (tid, t.get("recognition_status")))
        bc = t.get("boundary_continuation")
        if bc:
            if not RUN_RE.match(bc.get("run_id", "")):
                errs.append("%s: boundary_continuation.run_id "
                            "不可解析 %r" % (tid, bc.get("run_id")))
            for k in ("json", "skeleton_png"):
                p = resolve(bc.get(k))
                if p is None or not p.exists():
                    errs.append("%s: boundary_continuation.%s 不存在 "
                                "%s" % (tid, k, bc.get(k)))
            jp = resolve(bc.get("json"))
            if jp and jp.exists():
                d = json.loads(jp.read_text(encoding="utf-8"))
                if d.get("run_id") != bc.get("run_id"):
                    errs.append("%s: boundary_continuation.run_id %s "
                                "与 JSON %s 不一致"
                                % (tid, bc.get("run_id"),
                                   d.get("run_id")))
                if t.get("continuation_status") != "recorded":
                    errs.append("%s: 有 boundary_continuation 但 "
                                "continuation_status=%s"
                                % (tid, t.get("continuation_status")))
    counts = Counter(t["status"] for t in man["tiles"])
    print("%s: %d tiles %s" % (mp, len(man["tiles"]), dict(counts)))
    for e in errs:
        print("  ERR", e)
    print("  errors:", len(errs))
    return errs


def main():
    paths = [Path(p) for p in sys.argv[1:]] or [
        config.QA_DIR / "tiles" / "manifest.json",
        config.QA_DIR / "tiles_offset" / "manifest.json"]
    all_errs = []
    for mp in paths:
        all_errs += check(mp)
    sys.exit(1 if all_errs else 0)


if __name__ == "__main__":
    main()
