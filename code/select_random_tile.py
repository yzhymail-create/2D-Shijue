# -*- coding: utf-8 -*-
"""随机块选法记录（自家审查 Y-3，2026-12-03）。

GPT v2 整改 §5 随机块 T_r04_c01 的选法此前只写在报告里、无脚本
无顺序落盘，不可复现。本脚本把选法固化：

- 池：qa/tiles/manifest.json 中 status=="rendered" 的块（53 块，
  manifest 顺序）；
- 洗牌：random.seed(20261203) + random.shuffle；
- 规则：按洗牌顺序逐抽查已有 channel_fix JSON，卡扣区数>0 的
  第一块采用；无卡扣区/空块跳过（跳过理由以各块已生成的
  channel_fix JSON 为据：channels 数与 counts_after）。

职责边界（GPT 第三轮 P1-1，2026-12-03）：本脚本是**候选选择
器**，只读已有结果复现抽取顺序，不调用 run_channel_fix.py 真
跑，不能证明"随机抽样后自动运行"。真端到端运行器（调用生产
入口、存退出码/日志/输入哈希/代码版本）另立，不与本脚本混称。

运行后写 docs/随机块选法记录_20261203.json（含完整抽取序与前
三抽的处置）。被跳过块的探针产物即其 channel_fix JSON
（qa/work_<tile_id>/，与报告 §5 同批运行）。
"""
import glob
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261203


def main():
    man = json.loads((ROOT / "qa" / "tiles" / "manifest.json")
                     .read_text(encoding="utf-8"))
    pool = [t["tile_id"] for t in man["tiles"]
            if t["status"] == "rendered"]
    rng = random.Random(SEED)
    order = pool[:]
    rng.shuffle(order)

    draws = []
    adopted = None
    for i, tid in enumerate(order[:10], 1):
        rec = {"draw": i, "tile_id": tid}
        cands = sorted(glob.glob(
            str(ROOT / "qa" / ("work_%s" % tid)
                / "channel_fix_*.json")))
        if cands:
            d = json.loads(Path(cands[-1]).read_text(encoding="utf-8"))
            rec["probe_json"] = str(
                Path(cands[-1]).relative_to(ROOT))
            rec["n_clip_zones"] = len(d["channels"])
            rec["foreground_px"] = d["counts_after"]["foreground_px"]
            if rec["n_clip_zones"] > 0 and adopted is None:
                rec["disposition"] = "采用（有卡扣区）"
                adopted = tid
            elif rec["foreground_px"] == 0:
                rec["disposition"] = "跳过（空块，前景 0）"
            else:
                rec["disposition"] = "跳过（无卡扣区）"
        else:
            rec["disposition"] = "未试跑"
        draws.append(rec)
        if adopted is not None:
            break

    out = {"seed": SEED,
           "pool_rule": "manifest 中 status==rendered（manifest 顺序）",
           "pool_size": len(pool),
           "pool": pool,
           "shuffle_order": order,
           "draws": draws,
           "adopted": adopted,
           "note": "被跳过块的探针产物为各自 channel_fix JSON"
                   "（qa/work_<tile_id>/，2026-12-03 014335/014340 "
                   "同批运行）；本记录由 code/select_random_tile.py "
                   "生成，可复跑复现。"}
    out_path = ROOT / "docs" / "随机块选法记录_20261203.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print("池 %d 块，seed=%d" % (len(pool), SEED))
    for r in draws:
        print("第%d抽 %s -> %s" % (r["draw"], r["tile_id"],
                                  r["disposition"]))
    print("采用:", adopted)
    print("记录:", out_path)
    return 0 if adopted == "T_r04_c01" else 1


if __name__ == "__main__":
    sys.exit(main())
