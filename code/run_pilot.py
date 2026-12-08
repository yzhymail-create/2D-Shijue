# -*- coding: utf-8 -*-
"""试点主入口：渲染->遮表->追踪->OCR->绑定->校验->真值对比->出图出表。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_pilot.py
产出：qa/叠加图、output/参数表(JSON+Excel,带时间戳)、docs/试点报告_tileA.md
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

import bind
import check
import config
import ocr_tile
import render_tile
import trace_tile
import truth_eval
import zone


def load_gray(png_path):
    """PIL读图（中文路径安全），返回灰度numpy。"""
    img = Image.open(str(png_path)).convert("L")
    return np.array(img)


def draw_overlay(gray, entities, out_path, crop_px=None):
    """叠加图：自动通过段绿、待确认段橙、节点圈+机器编号。crop_px=(x1,y1,x2,y2)时裁放大图。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for s in entities["segments"]:
        pts = s["path_px"]
        color = (0, 180, 0) if s["status"] == "自动通过" else (0, 140, 255)
        for i in range(len(pts) - 1):
            cv2.line(vis, tuple(pts[i]), tuple(pts[i + 1]), color, 3)
    for n in entities["nodes"]:
        x, y = int(n["px"][0]), int(n["px"][1])
        color = (255, 0, 0) if n["status"] == "自动通过" else (0, 0, 255)
        cv2.circle(vis, (x, y), 14, color, 3)
        cv2.putText(vis, n["machine_id"], (x + 16, y - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
    if crop_px is not None:
        x1, y1, x2, y2 = crop_px
        vis = vis[y1:y2, x1:x2]
    cv2.imwrite(str(out_path), vis)
    return out_path


def write_excel(entities, checks, metrics, out_path):
    """参数表Excel：节点/段/待确认/校验四页（与JSON同一数据模型R27）。"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "节点"
    ws.append(["机器编号", "图面编号", "类型", "状态", "度数", "像素x", "像素y", "图纸x", "图纸y", "名称"])
    for n in entities["nodes"]:
        ws.append([n["machine_id"], n["drawing_label"], n["type"], n["status"], n["degree"],
                   n["px"][0], n["px"][1], n["drawing_xy"][0], n["drawing_xy"][1], n["name"]])
    ws2 = wb.create_sheet("路径段")
    ws2.append(["段编号", "端节点1", "端节点2", "端数", "长度", "长度来源", "长度状态", "长度单位", "段状态", "像素链长"])
    for s in entities["segments"]:
        ends = (s["end_nodes"] + ["", ""])[:2]
        ws2.append([s["seg_id"], ends[0], ends[1], s["n_end_nodes"], s["length"],
                    s["length_source"], s["length_status"], s["length_unit"],
                    s["status"], s["pixel_chain_len"]])
    ws3 = wb.create_sheet("段上点与待确认")
    ws3.append(["类别", "内容"])
    for o in entities["on_segment"]:
        ws3.append(["段上点", json.dumps(o, ensure_ascii=False)])
    for p in entities["pending"]:
        ws3.append(["待确认", json.dumps(p, ensure_ascii=False)])
    ws4 = wb.create_sheet("校验与指标")
    ws4.append(["项", "结果"])
    for k, v in checks.items():
        ws4.append([k, json.dumps(v, ensure_ascii=False)])
    for k in ("node_precision", "node_recall", "edge_precision", "edge_recall",
              "edge_fp_false_connections", "length_label_accuracy",
              "ocr_label_accuracy", "refusal_rate"):
        ws4.append([k, metrics.get(k)])
    wb.save(str(out_path))
    return out_path


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print("== 1 渲染 8px/单位 ==", flush=True)
    png_path, meta = render_tile.render_tile(config.PX_PER_UNIT, "8px")
    gray = load_gray(png_path)
    print("gray", gray.shape, flush=True)
    print("== 2 遮表 ==", flush=True)
    rects = zone.detect_tables(gray)
    mask = zone.make_mask(gray.shape, rects)
    zone.save_mask_overlay(gray, mask, rects, config.QA_DIR / "tileA_mask_overlay.png")
    print("tables:", rects, flush=True)
    print("== 3 追踪（主跑 Otsu）==", flush=True)
    tr = trace_tile.trace(gray, mask=mask)
    print(tr["stats"], flush=True)
    cv2.imwrite(str(config.WORK_DIR / "skeleton_8px.png"), tr["skeleton"])
    print("== 4 OCR ==", flush=True)
    ocr_items = ocr_tile.recognize_with_angle(gray)
    print("ocr items:", len(ocr_items), flush=True)
    with open(config.WORK_DIR / "ocr_raw.json", "w", encoding="utf-8") as f:
        json.dump(ocr_items, f, ensure_ascii=False, indent=1)
    print("== 5 绑定参数化 ==", flush=True)
    entities = bind.build_entities(tr, ocr_items, config.PX_PER_UNIT, bbox=config.TILEA_BBOX)
    print("nodes", len(entities["nodes"]), "segs", len(entities["segments"]),
          "onseg", len(entities["on_segment"]), "pending", len(entities["pending"]), flush=True)
    print("== 6 校验 ==", flush=True)
    checks = check.check_entities(entities)
    print(json.dumps({k: v for k, v in checks.items() if k != "node_degrees"},
                     ensure_ascii=False)[:1500], flush=True)
    print("== 7 稳定性对比（固定阈值）==", flush=True)
    tr_alt = trace_tile.trace(gray, mask=mask, fixed_threshold=config.ALT_THRESHOLD)
    ent_alt = bind.build_entities(tr_alt, ocr_items, config.PX_PER_UNIT, bbox=config.TILEA_BBOX)
    stab = {
        "main": tr["stats"], "alt_fixed_threshold": tr_alt["stats"],
        "alt_nodes": len(ent_alt["nodes"]), "alt_segments": len(ent_alt["segments"]),
        "main_nodes": len(entities["nodes"]), "main_segments": len(entities["segments"]),
    }
    print(stab, flush=True)
    print("== 8 真值对比 ==", flush=True)
    metrics = truth_eval.evaluate(entities, ocr_items)
    print(json.dumps({k: v for k, v in metrics.items() if k not in ("errors", "node_pairs")},
                     ensure_ascii=False), flush=True)
    print("== 9 出图出表 ==", flush=True)
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    draw_overlay(gray, entities, config.QA_DIR / "tileA_overlay_full.png")
    # 放大：N6周边（图纸26480~26620, 700~800 -> 像素）
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = config.TILEA_BBOX
    cx1, cx2 = int((26480 - x1) * ppu), int((26620 - x1) * ppu)
    cy1, cy2 = int((y2 - 800) * ppu), int((y2 - 700) * ppu)
    draw_overlay(gray, entities, config.QA_DIR / "tileA_overlay_zoom_N6.png",
                 crop_px=(cx1, cy1, cx2, cy2))
    out_json = config.OUT_DIR / ("tileA_params_%s.json" % ts)
    payload = {
        "generated_at": datetime.now().isoformat(),
        "provenance": {"render": meta, "config": {k: str(v) for k, v in vars(config).items()
                                                  if k.isupper()},
                       "algorithm": "harness_2d_reverse/code run_pilot v1 (Otsu+Zhang-Suen+RapidOCR)",
                       "ocr_engine": "rapidocr_onnxruntime (visual_tracer/ocr.py)"},
        "tables_masked": rects,
        "trace_stats": tr["stats"],
        "stability": stab,
        "nodes": entities["nodes"], "segments": entities["segments"],
        "on_segment": entities["on_segment"], "pending": entities["pending"],
        "checks": checks, "metrics": metrics,
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    out_xlsx = config.OUT_DIR / ("tileA_params_%s.xlsx" % ts)
    write_excel(entities, checks, metrics, out_xlsx)
    print("wrote", out_json, out_xlsx, flush=True)
    # 报告
    write_report(payload, ts)
    print("DONE", flush=True)
    return payload


def write_report(payload, ts):
    """写试点报告（指标/错误清单/未识别待确认/局限/来源链）。"""
    m = payload["metrics"]
    e = m["errors"]
    lines = []
    lines.append("# 试点报告：tileA小网（x26400~26800, y550~850）")
    lines.append("")
    lines.append("- 日期：%s（运行时间戳 %s）" % (datetime.now().strftime("%Y-%m-%d %H:%M"), ts))
    lines.append("- 依据：工程技术需求v2 / 实现方案描述v2；真值 `code/truth_tileA.json`（算法运行前人工看图冻结，坐标为看图估读、容差25单位）")
    lines.append("- 机器结果与人工手读分开标：真值为人工手读，识别结果为机器跑出。")
    lines.append("")
    lines.append("## 1. 计数")
    lines.append("- 遮表矩形数：%d（见 qa/tileA_mask_overlay.png）" % len(payload["tables_masked"]))
    lines.append("- 骨架：%s" % json.dumps(payload["trace_stats"], ensure_ascii=False))
    lines.append("- 节点 %d，段 %d，段上点 %d，待确认 %d" % (
        len(payload["nodes"]), len(payload["segments"]),
        len(payload["on_segment"]), len(payload["pending"])))
    lines.append("")
    lines.append("## 2. 五项指标（R30，误连优先R31）")
    lines.append("- 节点精确率 %.3f / 召回率 %.3f（TP=%d FP=%d FN=%d）" % (
        m["node_precision"], m["node_recall"], m["node_tp"], m["node_fp"], m["node_fn"]))
    lines.append("- 路径边精确率 %.3f / 召回率 %.3f（TP=%d，**误连FP=%d**，FN=%d，可比真值边=%d，机器边=%d）" % (
        m["edge_precision"], m["edge_recall"], m["edge_tp"],
        m["edge_fp_false_connections"], m["edge_fn"], m["comparable_truth_edges"], m["machine_edges"]))
    lines.append("- 长度标注认出率 %.3f（%d/%d）" % (m["length_label_accuracy"], m["length_hit"], m["length_total"]))
    lines.append("- OCR编号认出率 %.3f（%d/%d）" % (m["ocr_label_accuracy"], m["ocr_label_hit"], m["ocr_label_total"]))
    lines.append("- 拒识率 %.3f（%d/%d）" % (m["refusal_rate"], m["refused_records"], m["total_records"]))
    lines.append("")
    lines.append("## 3. 错误清单")
    lines.append("- 漏检真值节点：%s" % ("、".join(e["missed_truth_nodes"]) or "无"))
    lines.append("- 多检机器节点数：%d（%s）" % (len(e["extra_machine_nodes"]), "、".join(e["extra_machine_nodes"][:20])))
    lines.append("- 误连边数：%d" % len(e["false_edges"]))
    lines.append("- 漏检可比边：%s" % ("、".join(e["missed_comparable_edges"]) or "无"))
    lines.append("- 长度标注未认出：%s" % ("、".join(e["length_labels_missed"]) or "无"))
    lines.append("- 编号未认出：%s" % ("、".join(e["ocr_labels_missed"]) or "无"))
    lines.append("")
    lines.append("## 4. 校验（R4~R8/R19/R20）")
    for k, v in payload["checks"].items():
        if k == "node_degrees":
            continue
        lines.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:300]))
    lines.append("")
    lines.append("## 5. 稳定性（R22：Otsu vs 固定阈值%d）" % config.ALT_THRESHOLD)
    lines.append("- 主跑节点/段：%d/%d；对比组节点/段：%d/%d" % (
        payload["stability"]["main_nodes"], payload["stability"]["main_segments"],
        payload["stability"]["alt_nodes"], payload["stability"]["alt_segments"]))
    lines.append("- 主跑骨架统计：%s" % json.dumps(payload["stability"]["main"], ensure_ascii=False))
    lines.append("- 对比组骨架统计：%s" % json.dumps(payload["stability"]["alt_fixed_threshold"], ensure_ascii=False))
    lines.append("")
    lines.append("## 6. 待确认/未识别清单（节选，全量见参数表JSON）")
    for p in payload["pending"][:40]:
        lines.append("- %s" % json.dumps(p, ensure_ascii=False)[:250])
    lines.append("")
    lines.append("## 7. 已知局限（如实写）")
    lines.append("- 真值坐标为看图估读，节点匹配容差25单位；边对比只统计两端均匹配上的可比边，段上点（IPS/C）切分口径未确认，真值边与机器段口径不同，边指标为保守估计。")
    lines.append("- 连接器外形图内部线条未做端头团收束，团内分支一律待确认（R20），会拉低节点精确率。")
    lines.append("- 中文渲染为方框，中文功能名未识别（Q4）；只认英文/数字/编号。")
    lines.append("- 长度绑定用距离+字向，冲突不自动选；像素量测未冒充长度，长度单位标未确认（Q2）。")
    lines.append("- 独立验证区（R32）本轮未跑，试点结论不外推全图。")
    lines.append("")
    lines.append("## 8. 来源链（R25）")
    lines.append("- 源DXF哈希：%s" % payload["provenance"]["render"]["source_sha256"])
    lines.append("- 渲染：%s" % json.dumps(payload["provenance"]["render"], ensure_ascii=False)[:400])
    lines.append("- OCR原始结果：qa/work_tileA/ocr_raw.json（含框/角度/置信度/原文）")
    lines.append("- 叠加图：qa/tileA_overlay_full.png、qa/tileA_overlay_zoom_N6.png；遮罩图：qa/tileA_mask_overlay.png")
    lines.append("- 参数表：output/tileA_params_%s.json/.xlsx" % ts)
    lines.append("- 纯视觉审计：仅render_tile.py经visual_tracer/render.py碰DXF且只输出PNG+render.json；zone/trace_tile/ocr_tile/bind/check/truth_eval不import ezdxf、不读DXF实体。")
    with open(config.ROOT / "docs" / "试点报告_tileA.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
