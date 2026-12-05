# -*- coding: utf-8 -*-
"""拼接扩围试跑（不改 code/stitch_pilot.py）：monkeypatch TILES/OUT 后调 main()。
仅脚本用途，勿 import 复用（monkeypatch 不恢复，进程退出即消）。
网格块（T_r*）一律走 manifest；tileA/T2_* 沿用 stitch_pilot 原 TILES 条目；
两边都有且路径不同直接报错（Y-4）。启动时把 stitch_pilot.py+config.py 哈希
与 tile 清单落盘 expand_provenance.json（Y-5）。
用法：python3 stitch_expand.py <out_subdir> <tile_id,tile_id,...>"""
import argparse, hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
import stitch_pilot as sp

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

ap = argparse.ArgumentParser()
ap.add_argument("out_subdir")
ap.add_argument("tiles")
args = ap.parse_args()

out = (ROOT / "qa" / "work_batch65" / args.out_subdir).resolve()
if Path(args.out_subdir).name != args.out_subdir or ".." in args.out_subdir \
        or out.parent != (ROOT / "qa" / "work_batch65").resolve():
    ap.error("out_subdir 须为 qa/work_batch65/ 下单层目录名")
want = [x for x in args.tiles.split(",") if x]
if len(set(want)) != len(want):
    ap.error("tile 清单有重复")
orig = dict(sp.TILES)
man = json.loads((ROOT / "qa" / "tiles" / "manifest.json").read_text(encoding="utf-8"))
grid = {t["tile_id"]: (t.get("boundary_continuation") or {}).get("json") for t in man["tiles"]}
tiles = []
for tid in want:
    gpath, opath = grid.get(tid), orig.get(tid)
    if tid.startswith("T_r"):
        if not gpath:
            raise SystemExit(f"无 channel_fix JSON: {tid}")
        if opath and Path(opath).as_posix().lstrip("./") != Path(gpath).as_posix().lstrip("./"):
            raise SystemExit(f"{tid} manifest 与 stitch_pilot.TILES 路径不一致: {gpath} vs {opath}，停下人工选")
        tiles.append((tid, gpath))
    elif opath:
        tiles.append((tid, opath))
    else:
        raise SystemExit(f"无 channel_fix JSON: {tid}")
for tid, p in tiles:
    if not (ROOT / p).exists():
        raise SystemExit(f"JSON 不存在: {tid} {p}")
sp.TILES = tiles
sp.OUT = out
out.mkdir(parents=True, exist_ok=True)
(out / "expand_provenance.json").write_text(json.dumps({
    "stitch_pilot_py_sha256": sha256(ROOT / "code" / "stitch_pilot.py"),
    "config_py_sha256": sha256(ROOT / "code" / "config.py"),
    "tiles": [t for t, _ in tiles],
    "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, ensure_ascii=False, indent=1),
    encoding="utf-8")
print(f"stitch tiles={len(tiles)} out={sp.OUT}", flush=True)
t0 = time.time()
sp.main()
print(f"STITCH_EXPAND_DONE elapsed_s={round(time.time()-t0,1)} tiles={len(tiles)}", flush=True)
