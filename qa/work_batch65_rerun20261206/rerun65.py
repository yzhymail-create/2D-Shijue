# -*- coding: utf-8 -*-
"""65 块 clean 重跑 runner（GPT 第八轮后，用户 2026-12-06 拍板）。

在 clean worktree 内串行逐块调 code/run_channel_fix.py
（manifest 整文件读-改-写只适合串行，G-3），零参数改动。
进度落盘 qa/work_batch65_rerun20261206/progress.json，
逐块日志同目录 logs/。任一块失败记录后继续，最后汇总
退出码（有失败 → 2）。用法：python3 rerun65.py <worktree>
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

WT = Path(sys.argv[1]).resolve()
OUTD = WT / "qa" / "work_batch65_rerun20261206"
(OUTD / "logs").mkdir(parents=True, exist_ok=True)
man = json.loads((WT / "qa/tiles/manifest.json").read_text(encoding="utf-8"))
tiles = [t["tile_id"] for t in man["tiles"]]
assert len(tiles) == 65, len(tiles)
env = dict(os.environ)
env["PYTHONPATH"] = "/home/hatch/workspace/.pylibs:code"
prog_path = OUTD / "progress.json"
prog = {}
if prog_path.exists():
    prog = json.loads(prog_path.read_text(encoding="utf-8"))
t0 = time.time()
fails = []
for i, tid in enumerate(tiles, 1):
    if prog.get(tid, {}).get("exit") == 0:
        print(f"[{i}/65] {tid} skip (done)", flush=True)
        continue
    ts = time.time()
    log = OUTD / "logs" / f"{tid}.log"
    with open(log, "w", encoding="utf-8") as lf:
        r = subprocess.run(
            [sys.executable, "code/run_channel_fix.py", "--tile", tid],
            cwd=WT, env=env, stdout=lf, stderr=subprocess.STDOUT,
            timeout=1200)
    dt = round(time.time() - ts, 1)
    prog[tid] = {"exit": r.returncode, "seconds": dt,
                 "log": str(log.relative_to(WT))}
    prog_path.write_text(json.dumps(prog, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    print(f"[{i}/65] {tid} exit={r.returncode} {dt}s", flush=True)
    if r.returncode != 0:
        fails.append(tid)
print(f"RERUN65_DONE elapsed_s={round(time.time()-t0,1)} "
      f"ok={65-len(fails)} fail={len(fails)} {fails}", flush=True)
sys.exit(2 if fails else 0)
