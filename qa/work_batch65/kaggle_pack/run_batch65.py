# -*- coding: utf-8 -*-
"""全65块批量候选识别 runner（2026-12-05，用户说「开始」；同日审查整改版）。
只调 code/run_channel_fix.py 逐块跑，不改 code/ 参数（零参数改动）。
每块独立进程、落盘 manifest 回写（run_channel_fix 自带），本脚本只记进度。
断点续跑：启动时重读 manifest，已满足 tile_ok（R53字段五组齐+骨架PNG+run_id一致）的块跳过。
并发注意（R-1）：生产入口 manifest 是整文件读-改-写（G-3，只适合串行）；
默认 workers=1，>1 须显式 --allow-parallel-manifest-risk 才放行。
批后全量自检：65 块逐块 tile_ok，bad 非空则非零退出。
用法：python3 run_batch65.py [--tiles T_r00_c05,...] [--workers 1]
"""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "qa" / "tiles" / "manifest.json"
HERE = Path(__file__).parent
PROGRESS = HERE / "progress.json"
LOCK = HERE / "progress.lock"
LOGDIR = HERE / "logs"
LOGDIR.mkdir(exist_ok=True)
# R53 字段（五组）：bc JSON 里须齐这 6 个键
REQUIRED_BC_KEYS = ["tile_bbox_drawing", "px_to_drawing_transform",
                    "boundary_crossings", "boundary_near_segments",
                    "boundary_near_nodes", "overlap_objects"]

def read_json_retry(path, tries=3):
    """读 JSON 带重试（防并发写时读到截断文件，Y-2）。"""
    last = None
    for i in range(tries):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            last = e
            if i < tries - 1:
                time.sleep([0.2, 0.5, 1.0][min(i, 2)])
    raise last

def tile_ok(entry, pre_run_ids=None):
    """块是否已跑齐：bc 在、骨架PNG在、bc JSON 可解析且 R53 五组键齐、run_id 一致；
    pre_run_ids 给定时还要求 run_id 是本轮新跑的（不在启动前快照里，Y-1）。"""
    bc = entry.get("boundary_continuation") or {}
    png, jpath = bc.get("skeleton_png"), bc.get("json")
    if not (bc and png and jpath and (ROOT / png).exists() and (ROOT / jpath).exists()):
        return False
    try:
        d = read_json_retry(ROOT / jpath)
    except Exception:
        return False
    inner = d.get("boundary_continuation") or {}
    if any(k not in inner for k in REQUIRED_BC_KEYS):
        return False
    run_id = bc.get("run_id")
    if not run_id or d.get("run_id") != run_id:
        return False
    if pre_run_ids is not None and run_id in pre_run_ids:
        return False
    return True

def need_tiles():
    m = read_json_retry(MANIFEST)
    return [t["tile_id"] for t in m["tiles"] if not tile_ok(t)]

def load_progress():
    if PROGRESS.exists():
        try:
            return read_json_retry(PROGRESS)
        except Exception:
            bad = PROGRESS.with_name(f"progress.bad-{time.strftime('%Y%m%d_%H%M%S')}.json")
            PROGRESS.replace(bad)
            print(f"progress.json 损坏，已备份为 {bad.name}，按 manifest 重建", flush=True)
            m = read_json_retry(MANIFEST)
            done = {t["tile_id"]: {"ok": True, "rebuilt": True}
                    for t in m["tiles"] if tile_ok(t)}
            return {"done": done, "failed": {}, "started_at": None}
    return {"done": {}, "failed": {}, "started_at": None}

def save_progress(p):
    tmp = HERE / f"progress.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(PROGRESS)

def run_one(tile, pre_run_ids):
    t0 = time.time()
    env = dict(os.environ)
    parts = [str(ROOT / "code")]
    if env.get("PYTHONPATH"):
        parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(parts)
    log = LOGDIR / f"{tile}.log"
    with open(log, "w", encoding="utf-8") as lf:
        r = subprocess.run(
            [sys.executable, "code/run_channel_fix.py", "--tile", tile],
            cwd=str(ROOT), env=env, stdout=lf, stderr=subprocess.STDOUT,
            timeout=1200)
    el = round(time.time() - t0, 1)
    try:
        m = read_json_retry(MANIFEST)
    except Exception as e:
        return tile, {"exit": r.returncode, "elapsed_s": el, "ok": False,
                      "error": f"回读 manifest 失败（非识别失败）: {e!r}", "log": str(log)}
    entry = next((t for t in m["tiles"] if t["tile_id"] == tile), {})
    bc = entry.get("boundary_continuation") or {}
    ok = tile_ok(entry, pre_run_ids) and r.returncode == 0
    return tile, {"exit": r.returncode, "elapsed_s": el, "manifest_bc": bool(bc),
                  "skeleton_png": bc.get("skeleton_png"),
                  "run_id": bc.get("run_id"),
                  "ok": ok, "log": str(log)}

def full_selfcheck():
    m = read_json_retry(MANIFEST)
    bad = [t["tile_id"] for t in m["tiles"] if not tile_ok(t)]
    print(f"SELFCHECK total={len(m['tiles'])} bad={bad}", flush=True)
    return bad

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiles", default="")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--allow-parallel-manifest-risk", action="store_true",
                    help="已知 G-3 整文件 manifest 竞态仍要并行时显式放行")
    ap.add_argument("--selfcheck-only", action="store_true")
    args = ap.parse_args()
    if args.selfcheck_only:
        sys.exit(1 if full_selfcheck() else 0)
    if args.workers > 1 and not args.allow_parallel_manifest_risk:
        ap.error("workers>1 有 manifest 丢更新竞态（G-3）；默认串行，"
                 "确需并行加 --allow-parallel-manifest-risk")
    if LOCK.exists():
        raise SystemExit(f"已有 runner 在跑（{LOCK} 存在），先确认再删锁")
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
    try:
        tiles = [x for x in args.tiles.split(",") if x] or need_tiles()
        m0 = read_json_retry(MANIFEST)
        pre_run_ids = {(t.get("boundary_continuation") or {}).get("run_id") for t in m0["tiles"]}
        p = load_progress()
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        p["started_at"] = p.get("started_at") or now
        p["last_run_at"] = now
        save_progress(p)
        print(f"待跑 {len(tiles)} 块 workers={args.workers}", flush=True)
        run_done = run_failed = 0
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(run_one, t, pre_run_ids): t for t in tiles}
            for fut in as_completed(futs):
                tile = futs[fut]
                try:
                    _, res = fut.result()
                except Exception as e:  # 单块失败不中断全批
                    res = {"exit": -1, "elapsed_s": None, "ok": False, "error": repr(e)}
                if res.get("ok"):
                    p["done"][tile] = res; p["failed"].pop(tile, None); run_done += 1
                else:
                    p["failed"][tile] = res; run_failed += 1
                save_progress(p)
                print(f"{tile} ok={res.get('ok')} exit={res.get('exit')} "
                      f"{res.get('elapsed_s')}s done={len(p['done'])} failed={len(p['failed'])}",
                      flush=True)
        bad = full_selfcheck()
        print("BATCH_DONE", json.dumps({"this_run_done": run_done,
              "this_run_failed": run_failed, "total_done": len(p["done"]),
              "total_failed": len(p["failed"]), "selfcheck_bad": bad}))
        if bad:
            sys.exit(2)
    finally:
        LOCK.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
