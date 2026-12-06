# -*- coding: utf-8 -*-
"""65 块正式拼接 runner（preflight 门禁不绕过）。

从 eligibility manifest 取全部 eligible tile 构造请求，
调 stitch_pilot.main(tiles=...)——main 内先跑 fail-closed
preflight，全部通过才拼接；空间索引按 config 默认开。
用法：python3 stitch65.py <worktree>
"""
import json
import sys
import time
from pathlib import Path

WT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(WT / "code"))
import stitch_pilot as sp  # noqa: E402

man = json.loads((WT / "qa/stitch_pilot/"
                  "stitch_eligibility_manifest.json")
                 .read_text(encoding="utf-8"))
req = [(t["tile_id"], t["source_json"]) for t in man["tiles"]
       if t["status"] == "eligible"]
print(f"eligible 请求 {len(req)} 块", flush=True)
t0 = time.time()
try:
    sp.main(tiles=req)
except sp.PreflightError as e:
    print("PREFLIGHT_REJECTED:", e, flush=True)
    sys.exit(2)
print(f"STITCH65_DONE elapsed_s={round(time.time()-t0,1)}", flush=True)
res = json.loads((WT / "qa/stitch_pilot/stitch_result.json")
                 .read_text(encoding="utf-8"))
print("counts:", res["counts"], flush=True)
j = res.get("global_junctions") or []
amb = (res.get("status_counts") or {}).get("junctions", {}) \
    .get("ambiguous", 0)
print(f"junctions={len(j)} ambiguous={amb} "
      f"ratio={amb/len(j):.3f}" if j else "junctions=0", flush=True)
ce = res.get("continuation_edges") or []
prob = sum(1 for x in ce if x.get("status") == "probable")
print(f"continuation_edges={len(ce)} probable={prob} "
      f"ratio={prob/len(ce):.3f}" if ce else "continuation=0",
      flush=True)
