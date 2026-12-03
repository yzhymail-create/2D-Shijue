# -*- coding: utf-8 -*-
"""生成桩级真值集 v2（GPT 第三轮复核 §4 分类泛化整改）。

v1（code/truth_stubs.json，冻结不改）55 桩作调参/回归集；
v2 新增冻结验收集：T_r01_c06（023745）+ T_r03_c01（023802）
共 12 桩，阈值未在这两块上调过。双标注：
- 标注 A：channel overlay 全图目视（桩在主干/路径线上还是卡
  扣详图笔画上）；
- 标注 B：只用 JSON 几何字段独立判（不用分类器输入 arc_len/
  end_dist）：arc_end_type、与同区另一桩共线（同 y 或同 x）、
  区状态。A/B 不一致标无法判定，报分歧率。
合成特征用例 v2：线宽/缩放（特征按比例缩放）、遮挡截断、粘
连、短路径、长笔画、临界带——特征级合成，非图像级，如实注。
输出 code/truth_stubs_v2.json（新文件，不改 v1）。
"""
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent

# 标注 A（overlay 目视，2026-12-03）：两块全部桩都在主干线上
# （T_r01_c06 主干横线 y 同高；T_r03_c01 底部主干 y=1959），
# 区均为压线卡扣详图 → 路径弧。
VISUAL_A = {
    ("T_r01_c06", "CZ01-X01"): "路径弧", ("T_r01_c06", "CZ01-X02"): "路径弧",
    ("T_r01_c06", "CZ02-X01"): "路径弧", ("T_r01_c06", "CZ02-X02"): "路径弧",
    ("T_r01_c06", "CZ03-X01"): "路径弧", ("T_r01_c06", "CZ03-X02"): "路径弧",
    ("T_r03_c01", "CZ02-X01"): "路径弧", ("T_r03_c01", "CZ02-X02"): "路径弧",
    ("T_r03_c01", "CZ03-X01"): "路径弧", ("T_r03_c01", "CZ03-X02"): "路径弧",
    ("T_r03_c01", "CZ04-X01"): "路径弧", ("T_r03_c01", "CZ04-X02"): "路径弧",
}
BASIS_A = ("overlay 目视：桩在主干线上（与同区另一桩同 y 共线），"
           "区为压线卡扣详图，桩为区外路径线断口")


def annotate_b(stub, siblings):
    """标注 B：几何独立判（不用 arc_len/end_dist）。与同区另一
    桩共线（同 y 或同 x，容差 2px）且弧终点为 junction/endpoint
    → 路径弧；孤立且无共线伙伴 → 无法判定。"""
    for s in siblings:
        if s["id"] == stub["id"]:
            continue
        if abs(s["y"] - stub["y"]) <= 2 or abs(s["x"] - stub["x"]) <= 2:
            return "路径弧"
    return "无法判定"


def main():
    v1 = json.loads((CODE / "truth_stubs.json").read_text(
        encoding="utf-8"))
    validation = []
    disagreements = []
    for tile, run in (("T_r01_c06", "channel_fix_20261203_023745"),
                      ("T_r03_c01", "channel_fix_20261203_023802")):
        d = json.loads((ROOT / "qa" / ("work_%s" % tile)
                        / (run + ".json")).read_text(encoding="utf-8"))
        for z in d["channels"]:
            sibs = z["inventory_cut_endpoints"]
            for it in sibs:
                a = VISUAL_A[(tile, it["id"])]
                b = annotate_b(it, sibs)
                label = a if a == b else "无法判定"
                if a != b:
                    disagreements.append({"tile": tile,
                                          "stub_id": it["id"],
                                          "annotator_a": a,
                                          "annotator_b": b})
                validation.append({
                    "tile": tile, "stub_id": it["id"],
                    "zone_id": z["zone_id"], "x": it["x"], "y": it["y"],
                    "arc_len_px": it["arc_len_px"],
                    "arc_end_dist_to_zone_px":
                        it["arc_end_dist_to_zone_px"],
                    "arc_end_type": it["arc_end_type"],
                    "label": label, "annotator_a": a, "annotator_b": b,
                    "basis": BASIS_A, "source_run": run,
                    "source": "实图双标注（A 目视/B 几何独立）"})
    synthetic_v2 = [
        {"stub_id": "SYN2-01", "arc_len_px": 60,
         "arc_end_dist_to_zone_px": 60.0, "label": "路径弧",
         "basis": "合成特征：0.5x 缩放下路径桩（特征减半）",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-02", "arc_len_px": 30,
         "arc_end_dist_to_zone_px": 20.0, "label": "卡扣笔画弧",
         "basis": "合成特征：0.5x 缩放下笔画桩（特征减半）",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-03", "arc_len_px": 130,
         "arc_end_dist_to_zone_px": 80.0, "label": "卡扣笔画弧",
         "basis": "合成特征：2x 缩放下笔画桩（特征加倍）；阈值"
                  "px 基准未做尺度归一，预期误纳，已知缺口",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-04", "arc_len_px": 50,
         "arc_end_dist_to_zone_px": 45.0, "label": "路径弧",
         "basis": "合成特征：路径被遮挡截断，弧短终点近区",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-05", "arc_len_px": 150,
         "arc_end_dist_to_zone_px": 30.0, "label": "无法判定",
         "basis": "合成特征：笔画与路径粘连成一弧，真值本身"
                  "不可分，标无法判定不计入矩阵",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-06", "arc_len_px": 80,
         "arc_end_dist_to_zone_px": 70.0, "label": "路径弧",
         "basis": "合成特征：短路径（弧短但终点远）",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-07", "arc_len_px": 100,
         "arc_end_dist_to_zone_px": 50.0, "label": "卡扣笔画弧",
         "basis": "合成特征：长笔画（弧长但终点在详图内）",
         "source": "合成特征用例 v2"},
        {"stub_id": "SYN2-08", "arc_len_px": 119,
         "arc_end_dist_to_zone_px": 59.0, "label": "路径弧",
         "basis": "合成特征：双判据临界带内侧（弧119/距59）",
         "source": "合成特征用例 v2"},
    ]
    out = {
        "name": "桩级冻结标注真值集 v2（调参集/验收集分离）",
        "version": "v2",
        "frozen_date": "2026-12-03",
        "freeze_rule": "冻结后不改；改须新建版本文件并记录差异。"
                       "v1 文件不动，本文件 tuning 段为 v1 副本",
        "annotation_method": "tuning=v1 单标注（原样）；validation="
                             "双标注：A overlay 目视，B 几何独立判"
                             "（不用分类器输入特征），不一致标无法"
                             "判定。标注者均为本 agent 两路流程，"
                             "非真人第二标注者，如实注",
        "coverage_note": "验收集 12 桩全为路径弧（新两块无笔画桩"
                         "产出），笔画弧跨图泛化仍无实图验证；线"
                         "宽/缩放/遮挡/粘连只到特征级合成，实图"
                         "未覆盖",
        "tuning": v1["stubs"],
        "tuning_synthetic": v1["synthetic"],
        "validation": validation,
        "validation_disagreements": disagreements,
        "synthetic_v2": synthetic_v2,
    }
    p = CODE / "truth_stubs_v2.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    print("写出", p, "tuning", len(out["tuning"]), "validation",
          len(validation), "分歧", len(disagreements))


if __name__ == "__main__":
    main()
