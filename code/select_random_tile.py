# -*- coding: utf-8 -*-
"""随机块候选选择器（自家审查 Y-3 + GPT 第三轮复核 §6 整改）。

职责边界：本脚本是**候选选择器**，只读已有 channel_fix JSON
复现抽取顺序与逐抽处置，不调用 run_channel_fix.py 真跑，不能
证明"随机抽样后自动运行"。真端到端运行器另立，不与本脚本混称。

- 池：qa/tiles/manifest.json 中 status=="rendered" 的块（53 块，
  manifest 顺序）；
- 洗牌：random.Random(seed).shuffle（seed 默认 20261203）；
- 规则：按洗牌顺序逐抽查已有 channel_fix JSON（取最新一份），
  卡扣区数>0 的第一块采用；无卡扣区/空块跳过；无探针 JSON 的
  抽标"未试跑"，不凭缺 JSON 推断无卡扣区；
- --max-draws：最多遍历抽数（默认全池；旧版写死前 10 抽，复
  现不了第 14 抽 T_r01_c06 的采用过程，本版修）；
- --target：期望采用块，给定时校验采用结果是否一致（退出码）；
- 每抽记录探针 JSON 路径与 SHA256；记录写
  docs/随机块选法记录_v2_20261203.json（v1 记录保留不覆盖）。
"""
import argparse
import glob
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261203


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--max-draws", type=int, default=None,
                    help="最多遍历抽数（默认全池）")
    ap.add_argument("--target", default=None,
                    help="期望采用块 tile_id（校验用）")
    ap.add_argument("--out", default="docs/随机块选法记录_v2_20261203.json")
    args = ap.parse_args()

    man_path = ROOT / "qa" / "tiles" / "manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8"))
    pool = [t["tile_id"] for t in man["tiles"]
            if t["status"] == "rendered"]
    rng = random.Random(args.seed)
    order = pool[:]
    rng.shuffle(order)

    draws = []
    adopted = None
    limit = len(order) if args.max_draws is None else \
        min(args.max_draws, len(order))
    for i, tid in enumerate(order[:limit], 1):
        rec = {"draw": i, "tile_id": tid}
        cands = sorted(glob.glob(
            str(ROOT / "qa" / ("work_%s" % tid)
                / "channel_fix_*.json")))
        if cands:
            latest = Path(cands[-1])
            d = json.loads(latest.read_text(encoding="utf-8"))
            rec["probe_json"] = str(latest.relative_to(ROOT))
            rec["probe_json_sha256"] = sha256_file(latest)
            rec["n_clip_zones"] = len(d["channels"])
            rec["foreground_px"] = d["counts_after"]["foreground_px"]
            if rec["n_clip_zones"] > 0 and adopted is None:
                rec["disposition"] = "采用（有卡扣区）"
                adopted = tid
            elif rec["n_clip_zones"] > 0:
                rec["disposition"] = "有卡扣区（续抽候选，未采用）"
            elif rec["foreground_px"] == 0:
                rec["disposition"] = "跳过（空块，前景 0）"
            else:
                rec["disposition"] = "跳过（无卡扣区）"
        else:
            rec["disposition"] = "未试跑"
        draws.append(rec)
        # 给了 --max-draws 时不提前停：续抽处置也要落盘（复现第
        # 14 抽 T_r01_c06 的续抽采用过程）；adopted 仍记第一块
        if adopted is not None and args.max_draws is None:
            break

    out = {"seed": args.seed,
           "pool_rule": "manifest 中 status==rendered（manifest 顺序）",
           "pool_size": len(pool),
           "pool": pool,
           "manifest_sha256": sha256_file(man_path),
           "shuffle_order": order,
           "max_draws": args.max_draws,
           "draws": draws,
           "adopted": adopted,
           "note": "候选选择器（只读已有 channel_fix JSON 复现抽取"
                   "顺序与逐抽处置，不真跑）；被跳过块的探针产物"
                   "为各自 channel_fix JSON；v1 记录见 "
                   "docs/随机块选法记录_20261203.json，保留不覆盖。"}
    out_path = ROOT / args.out
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print("池 %d 块，seed=%d，遍历上限 %s" % (len(pool), args.seed,
                                              args.max_draws))
    for r in draws:
        print("第%d抽 %s -> %s" % (r["draw"], r["tile_id"],
                                  r["disposition"]))
    print("采用:", adopted)
    print("记录:", out_path)
    if args.target is not None:
        return 0 if adopted == args.target else 1
    return 0 if adopted is not None else 1


if __name__ == "__main__":
    sys.exit(main())
