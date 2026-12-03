# -*- coding: utf-8 -*-
"""桩分类混淆矩阵评估（GPT 第三轮 P0-3）。

读 code/truth_stubs.json 冻结真值集，用当前 classify_stub
（run_channel_fix，三分类）逐桩预测，输出混淆矩阵、每类
precision/recall、误排/误纳案例；旧二分类口径一并对照。
合成特征用例单列，不混入实图矩阵。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 eval_stubs.py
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


def old_classify(arc_len, end_dist):
    """旧二分类（2026-12-03 第三轮前）：OR 达标=path，否则笔画。"""
    if arc_len >= config.CLIP_CHANNEL_MIN_ARC_PX or \
            end_dist >= config.CHANNEL_STUB_END_FAR_PX:
        return "path"
    return "clip_stroke"


def matrix(stubs, fn):
    m = {t: {"路径弧": 0, "卡扣笔画弧": 0, "待定": 0} for t in LABELS}
    errors = []
    for s in stubs:
        if s["label"] not in LABELS:
            continue
        p = PRED[fn(s["arc_len_px"], s["arc_end_dist_to_zone_px"])]
        m[s["label"]][p] += 1
        if p != s["label"]:
            errors.append((s, p))
    return m, errors


def pr(m, cls):
    tp = m[cls][cls]
    fn_ = sum(m[cls].values()) - tp
    fp = sum(m[t][cls] for t in LABELS if t != cls)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn_) if tp + fn_ else 0.0
    return prec, rec, tp, fp, fn_


def main():
    truth = json.loads((Path(__file__).resolve().parent
                        / "truth_stubs.json").read_text(encoding="utf-8"))
    stubs = truth["stubs"]
    print("真值集 %s（冻结 %s）实图 %d 桩" % (
        truth["version"], truth["frozen_date"], len(stubs)))
    print("当前阈值：path 弧>=%d 或 距>=%d；笔画 弧<%d 且 距<%d"
          % (config.CLIP_CHANNEL_MIN_ARC_PX,
             config.CHANNEL_STUB_END_FAR_PX,
             config.CHANNEL_STUB_STROKE_ARC_MAX_PX,
             config.CHANNEL_STUB_STROKE_DIST_MAX_PX))
    for name, fn in [("当前三分类", classify_stub),
                     ("旧二分类（对照）", old_classify)]:
        m, errors = matrix(stubs, fn)
        print("\n== %s ==" % name)
        print("真值\\预测\t路径弧\t卡扣笔画弧\t待定")
        for t in LABELS:
            print("%s\t%d\t%d\t%d" % (t, m[t]["路径弧"],
                                      m[t]["卡扣笔画弧"], m[t]["待定"]))
        for cls in LABELS:
            prec, rec, tp, fp, fn_ = pr(m, cls)
            print("%s: P=%.3f R=%.3f (TP%d FP%d FN%d)"
                  % (cls, prec, rec, tp, fp, fn_))
        und = [s for s in stubs if s["label"] == "无法判定"]
        for s in und:
            print("无法判定桩 %s/%s 预测=%s（不计入矩阵）" % (
                s["tile"], s["stub_id"],
                PRED[fn(s["arc_len_px"],
                        s["arc_end_dist_to_zone_px"])]))
        if errors:
            print("误例：")
            for s, p in errors:
                kind = "误排路径弧" if s["label"] == "路径弧" \
                    else "误纳笔画弧"
                print("  %s %s/%s 真值=%s 预测=%s arc=%d dist=%.1f"
                      % (kind, s["tile"], s["stub_id"], s["label"], p,
                         s["arc_len_px"], s["arc_end_dist_to_zone_px"]))
        else:
            print("误例：无")
    print("\n== 合成特征用例（当前三分类）==")
    for s in truth["synthetic"]:
        p = PRED[classify_stub(s["arc_len_px"],
                               s["arc_end_dist_to_zone_px"])]
        print("%s 真值=%s 预测=%s arc=%d dist=%.0f（%s）" % (
            s["stub_id"], s["label"], p, s["arc_len_px"],
            s["arc_end_dist_to_zone_px"], s["basis"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
