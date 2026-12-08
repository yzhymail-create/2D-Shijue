# -*- coding: utf-8 -*-
"""独立验收单块运行器（需求 R32）：冻真值后只跑一次验收。

用法（在 code/ 下）：
  python3 run_acceptance.py            # 跑 config.ACCEPTANCE_TILE_ID
  python3 run_acceptance.py T_r03_c04  # 指定块（须与 config 一致才写验收指标）

流程：run_tiling.recognize_tile 单块全链（当前代码、参数不动）
  → eval5.evaluate_spec（指标规范 v2）对正式/候选双拓扑分别评价
  → anchors.anchor_metrics_one_to_one（规范 2.4，一对一分类）
  → 指标写 qa/tiles/<块>/acceptance_metrics_<时间戳>.json。
不改真值、不改参数、不为该块调参；重跑须另写原因并换时间戳文件，
不覆盖上一次验收指标（R32：真值冻结后只跑一次验收）。

eval 输入口径（v5 教训）：eval5.evaluate_spec 要的是 bind2 实体表
（nodes/segments/ocr_classified/on_segment），不是 params.json 里
的 topology 摘要——params 的 blk() 与 params7 同模型，不存
ocr_classified，直接传 topology 会 KeyError。ocr_classified 在
run_tiling S5b 里由 ocr_merged.json 经 bind1.classify 纯函数生成，
此处从已存的 ocr_merged.json 用同一函数、同一阈值原样重建，与内存
里那份逐项一致（不重跑识别、不改结果）。另：params.json 不存
trace4 filter_stats（run_steps5 的 anchor_filter_stats），故候选
拓扑的 anchor_topology_errors wrong_snap/wrong_cut 清单为空——这是
驱动口径缺口，不是“候选无错吸附”的结论，见报告；锚点主指标走
anchors 模块（用已存 anchors 列表），不受影响。
"""
import json
import sys
from datetime import datetime
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
import os
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import anchors
import bind as bind1
import config
import eval5
import run_tiling
import zone


def main():
    tid = sys.argv[1] if len(sys.argv) > 1 else config.ACCEPTANCE_TILE_ID
    assert config.ACCEPTANCE_TRUTH_FROZEN, "真值未冻结，不跑验收（R32）"
    truth_path = config.CODE_DIR / ("truth_%s.json" % tid)
    assert truth_path.is_file(), "缺真值文件 %s" % truth_path
    man = run_tiling.load_manifest()
    layout = zone.load_layout(run_tiling.LAYOUT_PATH)
    t = run_tiling.tile_by_id(man, tid)
    bbox = tuple(t["bbox_drawing"])
    ppu = config.PX_PER_UNIT
    stats = run_tiling.recognize_tile(man, tid, layout)
    params = json.loads((run_tiling.TILES_DIR / tid / "params.json").read_text(
        encoding="utf-8"))
    # ocr_classified 重建（与 run_tiling S5b 逐行一致，见模块 docstring）：
    # run_tiling 内存里的 entities 带 ocr_classified，但 params.json 的
    # blk() 不存它；此处从已存 ocr_merged.json 原样重建。
    merged_ocr = json.loads((run_tiling.TILES_DIR / tid / "ocr_merged.json").read_text(
        encoding="utf-8"))
    classified = []
    for it in merged_ocr:
        cat, norm = bind1.classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    formal = dict(params["formal_topology"], ocr_classified=classified,
                  topology_kind="正式拓扑")
    candidate = dict(params["candidate_topology"], ocr_classified=classified,
                     topology_kind="候选拓扑（未确认语义）")
    metrics = {
        "tile": tid,
        "truth": str(truth_path),
        "truth_frozen": True,
        "run_at": datetime.now().isoformat(),
        "code_head_note": "当前工作树代码跑验收；参数未改（config 除 ACCEPTANCE_TRUTH_FROZEN 外不动）",
        "formal": eval5.evaluate_spec(formal, truth_path, ppu, bbox=bbox),
        "candidate": eval5.evaluate_spec(candidate, truth_path, ppu, bbox=bbox),
        "anchors": anchors.anchor_metrics_one_to_one(
            params["anchors"], truth_path, bbox, ppu),
    }
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = run_tiling.TILES_DIR / tid / ("acceptance_metrics_%s.json" % ts)
    out.write_text(json.dumps(metrics, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("acceptance metrics -> %s" % out)
    for tag in ("formal", "candidate"):
        m = metrics[tag]
        print("%s nodes P/R %s/%s (TP%d FP%d FN%d) edges TP%d FP%d FN%d "
              "comparable %d len_bound %d/%d ocr %d/%d" % (
                  tag, m["node_precision"], m["node_recall"], m["node_tp"],
                  m["node_fp"], m["node_fn"], m["edge_tp"],
                  m["edge_fp_false_connections"], m["edge_fn"],
                  m["comparable_truth_edges"], m["length_bound"],
                  m["length_edges_total"], m["ocr_label_hit"],
                  m["ocr_label_total"]))
    print("anchors coverage", metrics["anchors"]["detection_coverage"],
          "usable", metrics["anchors"]["topology_usable_rate"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
