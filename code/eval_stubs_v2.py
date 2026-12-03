# -*- coding: utf-8 -*-
"""桩分类评估 v2（GPT 第三轮复核 §4）：调参集与冻结验收集分开报。

读 code/truth_stubs_v2.json：tuning（v1 55 桩，回归口径）与
validation（新两块 12 桩，阈值未调过）分别出混淆矩阵、每类
P/R、误排率（路径弧被判笔画/待定）与误纳率（笔画弧被判路径）；
双标注分歧率；合成 v2 逐例。阈值冻结不动（config CHANNEL_*）。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 eval_stubs_v2.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from run_channel_fix import classify_stub

LABELS = ["路径弧", "卡扣笔画弧"]
PRED = {"path": "路径弧", "clip_stroke": "卡扣笔画弧",
        "pending": "待定"}


def report(name, stubs):
    m = {t: {"路径弧": 0, "卡扣笔画弧": 0, "待定": 0} for t in LABELS}
    errors = []
    for s in stubs:
        if s["label"] not in LABELS:
            continue
        p = PRED[classify_stub(s["arc_len_px"],
                               s["arc_end_dist_to_zone_px"])]
        m[s["label"]][p] += 1
        if p != s["label"]:
            errors.append((s, p))
    print("\n== %s（%d 桩）==" % (name, len(stubs)))
    print("真值\\预测\t路径弧\t卡扣笔画弧\t待定")
    for t in LABELS:
        print("%s\t%d\t%d\t%d" % (t, m[t]["路径弧"],
                                  m[t]["卡扣笔画弧"], m[t]["待定"]))
    for cls in LABELS:
        tp = m[cls][cls]
        fn_ = sum(m[cls].values()) - tp
        fp = sum(m[t][cls] for t in LABELS if t != cls)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn_) if tp + fn_ else 0.0
        print("%s: P=%.3f R=%.3f (TP%d FP%d FN%d)"
              % (cls, prec, rec, tp, fp, fn_))
    n_path = sum(m["路径弧"].values())
    n_stroke = sum(m["卡扣笔画弧"].values())
    if n_path:
        print("误排率（路径弧未判路径）: %d/%d = %.3f"
              % (n_path - m["路径弧"]["路径弧"], n_path,
                 (n_path - m["路径弧"]["路径弧"]) / n_path))
    if n_stroke:
        print("误纳率（笔画弧判路径）: %d/%d = %.3f"
              % (m["卡扣笔画弧"]["路径弧"], n_stroke,
                 m["卡扣笔画弧"]["路径弧"] / n_stroke))
    else:
        print("误纳率：本集无笔画弧真值，不可算")
    und = [s for s in stubs if s["label"] == "无法判定"]
    for s in und:
        print("无法判定桩 %s/%s 预测=%s（不计入矩阵）" % (
            s.get("tile", "-"), s["stub_id"],
            PRED[classify_stub(s["arc_len_px"],
                               s["arc_end_dist_to_zone_px"])]))
    if errors:
        print("误例：")
        for s, p in errors:
            kind = "误排路径弧" if s["label"] == "路径弧" else "误纳笔画弧"
            print("  %s %s/%s 真值=%s 预测=%s arc=%d dist=%.1f"
                  % (kind, s.get("tile", "-"), s["stub_id"], s["label"],
                     p, s["arc_len_px"], s["arc_end_dist_to_zone_px"]))
    else:
        print("误例：无")
    return m


def main():
    truth = json.loads((Path(__file__).resolve().parent
                        / "truth_stubs_v2.json").read_text(
                            encoding="utf-8"))
    print("真值集 %s（冻结 %s）" % (truth["version"],
                                    truth["frozen_date"]))
    print("当前阈值（冻结）：path 弧>=%d 或 距>=%d；笔画 弧<%d 且 距<%d"
          % (config.CLIP_CHANNEL_MIN_ARC_PX,
             config.CHANNEL_STUB_END_FAR_PX,
             config.CHANNEL_STUB_STROKE_ARC_MAX_PX,
             config.CHANNEL_STUB_STROKE_DIST_MAX_PX))
    report("调参/回归集 tuning（v1 55 桩）", truth["tuning"])
    report("冻结验收集 validation（新两块 12 桩）",
           truth["validation"])
    dis = truth["validation_disagreements"]
    print("\n双标注分歧：%d/%d" % (len(dis), len(truth["validation"])))
    for d in dis:
        print("  %s/%s A=%s B=%s" % (d["tile"], d["stub_id"],
                                     d["annotator_a"],
                                     d["annotator_b"]))
    print("\n== 合成特征用例 v2 ==")
    for s in truth["synthetic_v2"]:
        p = PRED[classify_stub(s["arc_len_px"],
                               s["arc_end_dist_to_zone_px"])]
        mark = "OK" if p == s["label"] else "错"
        print("%s %s 真值=%s 预测=%s arc=%d dist=%.0f（%s）" % (
            mark, s["stub_id"], s["label"], p, s["arc_len_px"],
            s["arc_end_dist_to_zone_px"], s["basis"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
