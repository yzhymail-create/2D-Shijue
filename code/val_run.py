# -*- coding: utf-8 -*-
"""独立验证区单次验收主入口（R32）：第二轮管线原参数只跑一次，不调参。

流程同run_pilot2主跑：OCR->遮表->trace2->bind2->校验->真值对比->出图出表。
运行时仅切换 WORK_DIR 到验证区、换算显式传 val_render.VAL_BBOX（config.py 文件与全部阈值不动；全局 config.BBOX 已删，ACC-1）。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 val_run.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from PIL import Image

import bind2
import check
import config
import ocr_tile
import run_pilot
import run_pilot2
import trace2
import val_render
import val_truth_eval
import zone

# ---- 运行时切换到验证区（不改config.py文件、不改阈值）----
config.WORK_DIR = val_render.VAL_WORK


def load_gray(png_path):
    return np.array(Image.open(str(png_path)).convert("L"))


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    print("== 1 渲染/OCR（验证区8px，新跑）==", flush=True)
    png8 = config.WORK_DIR / "val_8px.png"
    if png8.exists() and (config.WORK_DIR / "render_8px.json").exists():
        meta = json.loads((config.WORK_DIR / "render_8px.json").read_text(encoding="utf-8"))
        print("reuse render", png8, flush=True)
    else:
        png8, meta = val_render.render_val()
    gray = load_gray(png8)
    ocr_path = config.WORK_DIR / "ocr_raw.json"
    if ocr_path.exists():
        ocr_items = json.loads(ocr_path.read_text(encoding="utf-8"))
        print("reuse ocr", len(ocr_items), flush=True)
    else:
        ocr_items = ocr_tile.recognize_with_angle(gray)
        ocr_path.write_text(json.dumps(ocr_items, ensure_ascii=False, indent=1),
                            encoding="utf-8")
        print("ocr items:", len(ocr_items), flush=True)
    print("== 2 遮表 ==", flush=True)
    rects = zone.detect_tables(gray)
    mask = zone.make_mask(gray.shape, rects)
    zone.save_mask_overlay(gray, mask, rects, config.QA_DIR / "val_mask_overlay.png")
    print("tables:", len(rects), flush=True)
    print("== 3 单次主跑 trace2+bind2（8px Otsu，原参数）==", flush=True)
    tr = trace2.trace2(gray, mask=mask, ocr_items=ocr_items,
                       fixed_threshold=None, scale=1.0)
    entities = bind2.build_entities2(tr, ocr_items, config.PX_PER_UNIT, bbox=val_render.VAL_BBOX, table_rects=rects)
    checks = check.check_entities(entities)
    metrics = val_truth_eval.evaluate(entities, ocr_items)
    print("trace stats:", tr["stats"], flush=True)
    print("bind stats:", entities["bind_stats"], flush=True)
    print("nodes", len(entities["nodes"]), "segs", len(entities["segments"]),
          "onseg", len(entities["on_segment"]), "pending", len(entities["pending"]), flush=True)
    print("metrics:", json.dumps(run_pilot2.metrics_brief(metrics), ensure_ascii=False), flush=True)
    cv2.imwrite(str(config.WORK_DIR / "skeleton_val_8px.png"), tr["skeleton"])
    cv2.imwrite(str(config.WORK_DIR / "erase_mask_val_8px.png"), tr["erase_mask"])
    print("== 4 出图出表 ==", flush=True)
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_png = config.QA_DIR / ("val_overlay_full_%s.png" % ts)
    zoom_png = config.QA_DIR / ("val_overlay_zoom_N71_%s.png" % ts)
    run_pilot2.draw_overlay2(gray, entities, full_png)
    # 放大：N71扇形分支周边（图纸26880~27020, 680~780 -> 像素）
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = val_render.VAL_BBOX
    cx1, cx2 = int((26880 - x1) * ppu), int((27020 - x1) * ppu)
    cy1, cy2 = int((y2 - 780) * ppu), int((y2 - 680) * ppu)
    run_pilot2.draw_overlay2(gray, entities, zoom_png, crop_px=(cx1, cy1, cx2, cy2))
    zoom2_png = config.QA_DIR / ("val_overlay_zoom_N70_%s.png" % ts)
    cx1, cx2 = int((27020 - x1) * ppu), int((27160 - x1) * ppu)
    cy1, cy2 = int((y2 - 800) * ppu), int((y2 - 700) * ppu)
    run_pilot2.draw_overlay2(gray, entities, zoom2_png, crop_px=(cx1, cy1, cx2, cy2))
    payload = {
        "generated_at": datetime.now().isoformat(), "round": "val-single-run",
        "provenance": {"render": meta,
                       "config": {k: str(v) for k, v in vars(config).items() if k.isupper()},
                       "config_note": "config.py文件未改；BBOX/WORK_DIR仅运行时切换到验证区，全部阈值与第二轮一致",
                       "algorithm": "harness_2d_reverse/code val_run（trace2+bind2第二轮原参数，单次运行）",
                       "ocr_engine": "rapidocr_onnxruntime (visual_tracer/ocr.py)",
                       "truth": "code/truth_val.json（算法运行前人工看图冻结）"},
        "tables_masked": rects, "trace_stats": tr["stats"],
        "bind_stats": entities["bind_stats"],
        "blob_zones": tr["blob_zones"],
        "nodes": entities["nodes"], "segments": entities["segments"],
        "on_segment": entities["on_segment"], "pending": entities["pending"],
        "checks": checks, "metrics": metrics,
        "overlay_full": str(full_png), "overlay_zoom": str(zoom_png),
        "overlay_zoom2": str(zoom2_png),
    }
    out_json = config.OUT_DIR / ("val_params_%s.json" % ts)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_xlsx = config.OUT_DIR / ("val_params_%s.xlsx" % ts)
    run_pilot.write_excel(entities, checks, metrics, out_xlsx)
    print("wrote", out_json, out_xlsx, full_png, zoom_png, zoom2_png, flush=True)
    write_report(payload, ts)
    print("DONE", flush=True)
    return payload


def write_report(payload, ts):
    """写独立验证报告（选区/真值/指标/错误/与tileA第二轮对比/不外推声明）。"""
    m, e = payload["metrics"], payload["metrics"]["errors"]
    truth = val_truth_eval.load_truth()
    n_key = len([n for n in truth["nodes"] if n["type"] in ("branch", "terminal")])
    n_onseg = len([n for n in truth["nodes"] if n["type"] == "on_segment_pending"])
    n_bound = len([n for n in truth["nodes"] if n["type"] == "boundary"])
    tilea2 = {"nodes": 39, "segments": 31, "node_precision": 0.308, "node_recall": 0.923,
              "edge_precision": 0.194, "edge_recall": 0.750, "edge_tp": 6,
              "edge_fp_false_connections": 25, "length_label_accuracy": 0.593,
              "ocr_label_accuracy": 0.955, "refusal_rate": 0.886}
    L = []
    L.append("# 验证报告：独立验证区（x26800~27200, y550~850）")
    L.append("")
    L.append("- 日期：%s（运行时间戳 %s）" % (datetime.now().strftime("%Y-%m-%d %H:%M"), ts))
    L.append("- 性质：R32独立验证，只跑一次、未调参；第二轮管线（trace2+bind2）原参数，config.py文件未改（BBOX/WORK_DIR仅运行时切换）")
    L.append("- 真值：`code/truth_val.json`（算法运行前人工看图冻结，坐标看图估读、容差25单位）")
    L.append("- 机器结果与人工手读分开标：真值为人工手读，识别结果为机器跑出。")
    L.append("")
    L.append("## 1. 选区理由")
    L.append("- 与tileA相邻不重叠（tileA为x26400~26800，本区x26800~27200，同y550~850），未参与任何调参。")
    L.append("- 困难样例齐备：主干N73~N21、图面明注交叉点N70（Cross at N70）、扇形分支N71（5路）、连接器端头9个（IP56/IP82/IP346/IP48/IP63B/IP63/IP58/IP59/IP45）、卡扣C34/C36/C65/C54/C46/C37/C38、搭接IPS03/24/25/70/48及IPS115~118四编号同点、斜线与竖线并存、多张孔位表贴近路径。")
    L.append("")
    L.append("## 2. 真值计数（人工手读，运行前冻结）")
    L.append("- 关键节点（branch+terminal）：%d；段上点（IPS/C，语义未确认）：%d；边界点：%d；边：%d；印刷长度标注：%d" % (
        n_key, n_onseg, n_bound, len(truth["edges"]), len(truth["printed_lengths_all"])))
    L.append("- 语义未确认对象（IPS/C/IP端头/N圈中心）只记位置标待确认，不预设切分口径；斜线N71-N70三段标注160/83/59按C67/C66位置切分、IPS115~118同点四编号只以IPS115建边，均在真值note中注明。")
    L.append("")
    L.append("## 3. 机器计数")
    L.append("- 遮表矩形数：%d（见 qa/val_mask_overlay.png）" % len(payload["tables_masked"]))
    L.append("- 骨架：%s" % json.dumps(payload["trace_stats"], ensure_ascii=False))
    L.append("- 节点 %d，段 %d，段上点 %d，待确认 %d" % (
        len(payload["nodes"]), len(payload["segments"]),
        len(payload["on_segment"]), len(payload["pending"])))
    L.append("")
    L.append("## 4. 五项指标（与试点报告同口径，误连优先）")
    L.append("- 节点精确率 %.3f / 召回率 %.3f（TP=%d FP=%d FN=%d）" % (
        m["node_precision"], m["node_recall"], m["node_tp"], m["node_fp"], m["node_fn"]))
    L.append("- 路径边精确率 %.3f / 召回率 %.3f（TP=%d，**误连FP=%d**，FN=%d，可比真值边=%d，机器边=%d）" % (
        m["edge_precision"], m["edge_recall"], m["edge_tp"],
        m["edge_fp_false_connections"], m["edge_fn"], m["comparable_truth_edges"], m["machine_edges"]))
    L.append("- 长度标注认出率 %.3f（%d/%d）" % (m["length_label_accuracy"], m["length_hit"], m["length_total"]))
    L.append("- OCR编号认出率 %.3f（%d/%d）" % (m["ocr_label_accuracy"], m["ocr_label_hit"], m["ocr_label_total"]))
    L.append("- 拒识率 %.3f（%d/%d）" % (m["refusal_rate"], m["refused_records"], m["total_records"]))
    L.append("")
    L.append("## 5. 错误清单")
    L.append("- 漏检真值节点：%s" % ("、".join(e["missed_truth_nodes"]) or "无"))
    L.append("- 多检机器节点数：%d（%s）" % (len(e["extra_machine_nodes"]), "、".join(e["extra_machine_nodes"][:20])))
    L.append("- 误连边数：%d" % len(e["false_edges"]))
    L.append("- 漏检可比边：%s" % ("、".join(e["missed_comparable_edges"]) or "无"))
    L.append("- 长度标注未认出：%s" % ("、".join(e["length_labels_missed"]) or "无"))
    L.append("- 编号未认出：%s" % ("、".join(e["ocr_labels_missed"]) or "无"))
    L.append("")
    L.append("## 6. 校验（R4~R8/R19/R20）")
    for k, v in payload["checks"].items():
        if k == "node_degrees":
            continue
        L.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:300]))
    L.append("")
    L.append("## 7. 与tileA第二轮对比")
    L.append("")
    L.append("| 指标 | tileA第二轮（调参区） | 独立验证区（单次未调参） |")
    L.append("|---|---|---|")
    L.append("| 节点数/段数 | %d/%d | %d/%d |" % (
        tilea2["nodes"], tilea2["segments"], len(payload["nodes"]), len(payload["segments"])))
    L.append("| 节点精确率/召回率 | %.3f/%.3f | %.3f/%.3f |" % (
        tilea2["node_precision"], tilea2["node_recall"], m["node_precision"], m["node_recall"]))
    L.append("| 边精确率/召回率（误连FP） | %.3f/%.3f（%d） | %.3f/%.3f（%d） |" % (
        tilea2["edge_precision"], tilea2["edge_recall"], tilea2["edge_fp_false_connections"],
        m["edge_precision"], m["edge_recall"], m["edge_fp_false_connections"]))
    L.append("| 长度认出率 | %.3f | %.3f |" % (tilea2["length_label_accuracy"], m["length_label_accuracy"]))
    L.append("| OCR编号认出率 | %.3f | %.3f |" % (tilea2["ocr_label_accuracy"], m["ocr_label_accuracy"]))
    L.append("| 拒识率 | %.3f | %.3f |" % (tilea2["refusal_rate"], m["refusal_rate"]))
    L.append("")
    L.append("## 8. 待确认/未识别清单（节选，全量见参数表JSON）")
    for p in payload["pending"][:40]:
        L.append("- %s" % json.dumps(p, ensure_ascii=False)[:250])
    L.append("")
    L.append("## 9. 结论与不外推声明（如实写）")
    L.append("- 本报告只对本验证块（x26800~27200, y550~850）单次运行结果负责，**不外推全图、不外推其他图纸**；全图批量前须另行验收。")
    L.append("- 真值坐标为看图估读，容差25单位；边对比只统计两端均匹配的可比边，段上点（IPS/C）切分口径未确认，边指标为保守估计。")
    L.append("- 本次只跑一次，未为过验收调参重跑；管线报错修bug重跑情况：见运行记录（无则为一次跑通）。")
    L.append("- 中文渲染为方框，中文功能名未识别（Q4）；长度单位标未确认（Q2）。")
    L.append("")
    L.append("## 10. 来源链（R25）")
    L.append("- 源DXF哈希：%s" % payload["provenance"]["render"]["source_sha256"])
    L.append("- 渲染：qa/work_val/val_8px.png + render_8px.json（8px/单位，bbox见真值meta）；OCR原始结果：qa/work_val/ocr_raw.json")
    L.append("- 叠加图：%s、%s、%s；遮罩图：qa/val_mask_overlay.png" % (
        Path(payload["overlay_full"]).name, Path(payload["overlay_zoom"]).name,
        Path(payload["overlay_zoom2"]).name))
    L.append("- 参数表：output/val_params_%s.json/.xlsx" % ts)
    L.append("- 纯视觉审计：仅val_render.py经visual_tracer/render.py碰DXF且只输出PNG+render.json；zone/trace2/ocr_tile/bind2/check/val_truth_eval不import ezdxf、不读DXF实体。config.py文件未改，阈值与第二轮一致。")
    with open(config.ROOT / "docs" / "验证报告_独立区.md", "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
