# -*- coding: utf-8 -*-
"""试点第二轮主入口：OCR->文字擦除->trace2->bind2->校验->真值对比->出图出表。

相对首跑(run_pilot.py)：文字擦除、符号团过滤/收束、度数2链合并、
逻辑节点绑定；稳定性按GPT第二轮要求分开测两组：
  组T 固定分辨率(8px)变阈值(Otsu vs 固定170)；
  组R 固定阈值法(Otsu)变分辨率(8px vs 4px)。
8px渲染与OCR复用首跑产物（同图同参数，来源链注明）；4px组新渲染新OCR。
用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_pilot2.py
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
import render_tile
import run_pilot
import trace2
import truth_eval
import zone


def load_gray(png_path):
    """PIL读图（中文路径安全），返回灰度numpy。"""
    return np.array(Image.open(str(png_path)).convert("L"))


def draw_overlay2(gray, entities, out_path, crop_px=None):
    """叠加图第二轮：段像素链打点（绿=自动通过，橙=待确认），节点圈+编号。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for s in entities["segments"]:
        color = (0, 180, 0) if s["status"] == "自动通过" else (0, 140, 255)
        for (x, y) in s["path_px"]:
            cv2.circle(vis, (int(x), int(y)), 3, color, -1)
    for n in entities["nodes"]:
        x, y = int(n["px"][0]), int(n["px"][1])
        color = (255, 0, 0) if n["status"] == "自动通过" else (0, 0, 255)
        cv2.circle(vis, (x, y), 14, color, 3)
        lab = n["drawing_label"] if n["drawing_label"] != "未识别" else n["machine_id"]
        cv2.putText(vis, lab, (x + 16, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
    if crop_px is not None:
        x1, y1, x2, y2 = crop_px
        vis = vis[y1:y2, x1:x2]
    cv2.imwrite(str(out_path), vis)
    return out_path


def run_once(gray, mask, ocr_items, px_per_unit, bbox=None, fixed_threshold=None, table_rects=None):
    """跑一遍trace2+bind2+校验+真值，返回 (entities, checks, metrics, trace_res)。bbox 必传（ACC-1）。"""
    if bbox is None:
        raise ValueError("run_once: bbox 必传（ACC-1）")
    scale = px_per_unit / 8.0
    tr = trace2.trace2(gray, mask=mask, ocr_items=ocr_items,
                       fixed_threshold=fixed_threshold, scale=scale)
    entities = bind2.build_entities2(tr, ocr_items, px_per_unit, bbox=bbox, table_rects=table_rects)
    checks = check.check_entities(entities)
    metrics = truth_eval.evaluate(entities, ocr_items)
    return entities, checks, metrics, tr


def metrics_brief(m):
    """指标摘要（稳定性组对比用）。"""
    return {"node_precision": m["node_precision"], "node_recall": m["node_recall"],
            "edge_precision": m["edge_precision"], "edge_recall": m["edge_recall"],
            "edge_tp": m["edge_tp"], "edge_fp_false_connections": m["edge_fp_false_connections"],
            "length_label_accuracy": m["length_label_accuracy"],
            "ocr_label_accuracy": m["ocr_label_accuracy"],
            "refusal_rate": m["refusal_rate"]}


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    print("== 1 渲染/OCR（复用首跑8px产物）==", flush=True)
    png8 = config.WORK_DIR / "tileA_8px.png"
    if png8.exists() and (config.WORK_DIR / "render_8px.json").exists():
        meta = json.loads((config.WORK_DIR / "render_8px.json").read_text(encoding="utf-8"))
        print("reuse", png8, flush=True)
    else:
        png8, meta = render_tile.render_tile(config.PX_PER_UNIT, "8px")
    gray = load_gray(png8)
    ocr_path = config.WORK_DIR / "ocr_raw.json"
    if ocr_path.exists():
        ocr_items = json.loads(ocr_path.read_text(encoding="utf-8"))
        print("reuse ocr", len(ocr_items), flush=True)
    else:
        ocr_items = ocr_tile.recognize_with_angle(gray)
        ocr_path.write_text(json.dumps(ocr_items, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print("== 2 遮表 ==", flush=True)
    rects = zone.detect_tables(gray)
    mask = zone.make_mask(gray.shape, rects)
    print("tables:", len(rects), flush=True)
    print("== 3 主跑 trace2+bind2（8px Otsu）==", flush=True)
    entities, checks, metrics, tr = run_once(gray, mask, ocr_items, config.PX_PER_UNIT,
                                             bbox=config.TILEA_BBOX, table_rects=rects)
    print("trace stats:", tr["stats"], flush=True)
    print("bind stats:", entities["bind_stats"], flush=True)
    print("nodes", len(entities["nodes"]), "segs", len(entities["segments"]),
          "onseg", len(entities["on_segment"]), "pending", len(entities["pending"]), flush=True)
    print("metrics:", json.dumps(metrics_brief(metrics), ensure_ascii=False), flush=True)
    cv2.imwrite(str(config.WORK_DIR / "skeleton2_8px.png"), tr["skeleton"])
    cv2.imwrite(str(config.WORK_DIR / "erase_mask_8px.png"), tr["erase_mask"])
    print("== 4 稳定性组T：固定8px变阈值170 ==", flush=True)
    ent_t, _, met_t, tr_t = run_once(gray, mask, ocr_items, config.PX_PER_UNIT,
                                     bbox=config.TILEA_BBOX,
                                     fixed_threshold=config.ALT_THRESHOLD, table_rects=rects)
    stab_t = {"trace_stats": tr_t["stats"], "nodes": len(ent_t["nodes"]),
              "segments": len(ent_t["segments"]), "metrics": metrics_brief(met_t)}
    print(stab_t, flush=True)
    print("== 5 稳定性组R：固定Otsu变分辨率4px ==", flush=True)
    png4, meta4 = render_tile.render_tile(config.PX_PER_UNIT_ALT, "4px")
    gray4 = load_gray(png4)
    ocr4 = ocr_tile.recognize_with_angle(gray4)
    (config.WORK_DIR / "ocr_raw_4px.json").write_text(
        json.dumps(ocr4, ensure_ascii=False, indent=1), encoding="utf-8")
    # 4px组遮罩：8px表格矩形按分辨率比例缩放（zone阈值为8px基准，
    # 直接在4px图上检会检出盖住95%图面的巨矩形，实测教训）
    ratio = config.PX_PER_UNIT_ALT / config.PX_PER_UNIT
    rects4 = [(int(x * ratio), int(y * ratio), int(w * ratio), int(h * ratio))
              for (x, y, w, h) in rects]
    mask4 = zone.make_mask(gray4.shape, rects4)
    ent_r, _, met_r, tr_r = run_once(gray4, mask4, ocr4, config.PX_PER_UNIT_ALT,
                                     bbox=config.TILEA_BBOX, table_rects=rects4)
    stab_r = {"trace_stats": tr_r["stats"], "nodes": len(ent_r["nodes"]),
              "segments": len(ent_r["segments"]), "metrics": metrics_brief(met_r),
              "ocr_items_4px": len(ocr4), "tables_4px": len(rects4)}
    print(stab_r, flush=True)
    print("== 6 出图出表 ==", flush=True)
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_png = config.QA_DIR / ("tileA_overlay2_full_%s.png" % ts)
    zoom_png = config.QA_DIR / ("tileA_overlay2_zoom_N6_%s.png" % ts)
    draw_overlay2(gray, entities, full_png)
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = config.TILEA_BBOX
    cx1, cx2 = int((26480 - x1) * ppu), int((26620 - x1) * ppu)
    cy1, cy2 = int((y2 - 800) * ppu), int((y2 - 700) * ppu)
    draw_overlay2(gray, entities, zoom_png, crop_px=(cx1, cy1, cx2, cy2))
    payload = {
        "generated_at": datetime.now().isoformat(), "round": 2,
        "provenance": {"render": meta, "render_4px": meta4,
                       "ocr_reuse": "qa/work_tileA/ocr_raw.json（首跑同图OCR，未重跑）",
                       "config": {k: str(v) for k, v in vars(config).items() if k.isupper()},
                       "algorithm": "harness_2d_reverse/code run_pilot2（文字擦除+符号团过滤/短弧收缩+度数2链合并+逻辑节点绑定）",
                       "ocr_engine": "rapidocr_onnxruntime (visual_tracer/ocr.py)"},
        "tables_masked": rects, "trace_stats": tr["stats"],
        "bind_stats": entities["bind_stats"],
        "blob_zones": tr["blob_zones"],
        "stability_threshold_group": stab_t, "stability_resolution_group": stab_r,
        "nodes": entities["nodes"], "segments": entities["segments"],
        "on_segment": entities["on_segment"], "pending": entities["pending"],
        "checks": checks, "metrics": metrics,
        "overlay_full": str(full_png), "overlay_zoom": str(zoom_png),
    }
    out_json = config.OUT_DIR / ("tileA_params2_%s.json" % ts)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_xlsx = config.OUT_DIR / ("tileA_params2_%s.xlsx" % ts)
    run_pilot.write_excel(entities, checks, metrics, out_xlsx)
    print("wrote", out_json, out_xlsx, full_png, zoom_png, flush=True)
    append_report(payload, ts)
    print("DONE", flush=True)
    return payload


def append_report(payload, ts):
    """向试点报告追加第二轮章节（新旧对比/稳定性双组/错误变化/局限）。"""
    m, e = payload["metrics"], payload["metrics"]["errors"]
    r1 = {"node_precision": 0.027, "node_recall": 1.000, "node_tp": 13, "node_fp": 476,
          "edge_precision": 0.000, "edge_recall": 0.000, "edge_tp": 0,
          "edge_fp_false_connections": 404, "length_label_accuracy": 0.593,
          "ocr_label_accuracy": 0.955, "refusal_rate": 0.980, "nodes": 489, "segments": 560}
    lines = ["", "## 10. 第二轮改进（%s，运行时间戳 %s）" % (
        datetime.now().strftime("%Y-%m-%d %H:%M"), ts), ""]
    lines.append("真值未改（code/truth_tileA.json冻结），同块同真值重跑。本轮四项：文字擦除（OCR旋转框）、符号团过滤+短弧收缩、度数2链合并（带N/IP标签节点不合并）、编号绑定候选只留逻辑节点。")
    lines.append("")
    lines.append("### 10.1 新旧五项指标对比")
    lines.append("")
    lines.append("| 指标 | 首跑 | 第二轮 |")
    lines.append("|---|---|---|")
    lines.append("| 节点数/段数 | %d/%d | %d/%d |" % (
        r1["nodes"], r1["segments"], len(payload["nodes"]), len(payload["segments"])))
    lines.append("| 节点精确率/召回率 | %.3f/%.3f (TP=%d FP=%d) | %.3f/%.3f (TP=%d FP=%d FN=%d) |" % (
        r1["node_precision"], r1["node_recall"], r1["node_tp"], r1["node_fp"],
        m["node_precision"], m["node_recall"], m["node_tp"], m["node_fp"], m["node_fn"]))
    lines.append("| 边精确率/召回率 | %.3f/%.3f (TP=%d 误连FP=%d) | %.3f/%.3f (TP=%d 误连FP=%d FN=%d，可比边=%d，机器边=%d) |" % (
        r1["edge_precision"], r1["edge_recall"], r1["edge_tp"], r1["edge_fp_false_connections"],
        m["edge_precision"], m["edge_recall"], m["edge_tp"], m["edge_fp_false_connections"],
        m["edge_fn"], m["comparable_truth_edges"], m["machine_edges"]))
    lines.append("| 长度标注认出率 | %.3f | %.3f (%d/%d) |" % (
        r1["length_label_accuracy"], m["length_label_accuracy"], m["length_hit"], m["length_total"]))
    lines.append("| OCR编号认出率 | %.3f | %.3f (%d/%d) |" % (
        r1["ocr_label_accuracy"], m["ocr_label_accuracy"], m["ocr_label_hit"], m["ocr_label_total"]))
    lines.append("| 拒识率 | %.3f | %.3f (%d/%d) |" % (
        r1["refusal_rate"], m["refusal_rate"], m["refused_records"], m["total_records"]))
    lines.append("")
    lines.append("### 10.2 追踪/绑定统计")
    lines.append("- trace2：%s" % json.dumps(payload["trace_stats"], ensure_ascii=False))
    lines.append("- bind2：%s" % json.dumps(payload["bind_stats"], ensure_ascii=False))
    lines.append("- 符号团剔除域数：%d（明细见参数表JSON blob_zones）；文字擦除断口待确认：%d" % (
        len(payload["blob_zones"]), payload["trace_stats"].get("text_erase_breaks", 0)))
    lines.append("")
    lines.append("### 10.3 错误清单变化")
    lines.append("- 漏检真值节点：%s" % ("、".join(e["missed_truth_nodes"]) or "无"))
    lines.append("- 多检机器节点数：%d（%s）" % (
        len(e["extra_machine_nodes"]), "、".join(e["extra_machine_nodes"][:20])))
    lines.append("- 误连边数：%d（首跑404）" % len(e["false_edges"]))
    lines.append("- 漏检可比边：%s" % ("、".join(e["missed_comparable_edges"]) or "无"))
    lines.append("- 长度标注未认出：%s" % ("、".join(e["length_labels_missed"]) or "无"))
    lines.append("- 编号未认出：%s" % ("、".join(e["ocr_labels_missed"]) or "无"))
    lines.append("")
    lines.append("### 10.4 校验（R4~R8/R19/R20）")
    for k, v in payload["checks"].items():
        if k == "node_degrees":
            continue
        lines.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:300]))
    lines.append("")
    lines.append("### 10.5 稳定性双组（GPT第二轮要求：分开测）")
    st, sr = payload["stability_threshold_group"], payload["stability_resolution_group"]
    lines.append("- 组T 固定8px变阈值（Otsu主跑 vs 固定%d）：节点/段 %d/%d vs %d/%d；指标 %s" % (
        config.ALT_THRESHOLD, len(payload["nodes"]), len(payload["segments"]),
        st["nodes"], st["segments"], json.dumps(st["metrics"], ensure_ascii=False)))
    lines.append("- 组T骨架统计：%s" % json.dumps(st["trace_stats"], ensure_ascii=False))
    lines.append("- 组R 固定Otsu变分辨率（8px vs 4px）：节点/段 %d/%d vs %d/%d；4px OCR条数%d；指标 %s" % (
        len(payload["nodes"]), len(payload["segments"]), sr["nodes"], sr["segments"],
        sr["ocr_items_4px"], json.dumps(sr["metrics"], ensure_ascii=False)))
    lines.append("- 组R骨架统计：%s" % json.dumps(sr["trace_stats"], ensure_ascii=False))
    lines.append("")
    lines.append("### 10.6 待确认/未识别清单（节选，全量见参数表JSON）")
    for p in payload["pending"][:40]:
        lines.append("- %s" % json.dumps(p, ensure_ascii=False)[:250])
    lines.append("")
    lines.append("- 编号绑定：N/IP标签绑上%d个（首跑1/13）；段长度绑上%d段（来源=标注），冲突%d处进待确认。" % (
        payload["bind_stats"]["labels_bound"],
        sum(1 for s in payload["segments"] if s["length_source"] == "标注"),
        sum(1 for p in payload["pending"] if p["kind"] == "length_conflict")))
    lines.append("")
    lines.append("### 10.7 已知局限（如实写）")
    lines.append("- 真值坐标为看图估读，容差25单位；边对比只统计两端均匹配的可比边，段上点（IPS/C）切分口径未确认，边指标为保守估计。")
    lines.append("- 长度绑定：合并段跨多条真值边时一段多字，按拒识规则记待确认不自动选；旋转数字（72/82/55/205/95/140）OCR未认出为整数，相关段长度未识别。长度认出率指标按OCR原文多重集计，与绑定分开。")
    lines.append("- 双生节点：文字擦除断口在N23/IP23圈旁留下近距离端点节点，真值贪心匹配可能选错双生节点，造成个别边在指标上漏检而图面上段实际连在带标签节点上（见叠加图）。")
    lines.append("- R5口径冲突：真值中N58/N7本身度数=2（圈在直线上），与R5“分支点度数>=3”不一致，校验报bad属口径问题非识别错误，待需求口径确认。")
    lines.append("- IP83：C04与测量点⊙之间路径被“170”文字擦除擦断，⊙小圈被小连通域规则剔除，IP83标签绑到C04处节点，真值匹配超容差记漏检。")
    lines.append("- 文字擦除会擦断穿过文字区的路径，断口记待确认未桥接，可能造成漏边。")
    lines.append("- 符号团按填充率/分支密度整团剔除，团内不建节点；与线束相连的图标靠短弧收缩并入邻近节点。")
    lines.append("- 遮罩误伤（IP76/IP80外形判表格）本轮未改zone，仍在；主干路径未被遮断靠叠加图核。")
    lines.append("- 中文渲染为方框，中文功能名未识别（Q4）；长度单位标未确认（Q2）；独立验证区（R32）未跑，结论不外推全图。")
    lines.append("")
    lines.append("### 10.8 来源链（R25）")
    lines.append("- 源DXF哈希：%s" % payload["provenance"]["render"]["source_sha256"])
    lines.append("- 8px渲染/OCR复用首跑产物（同图同参数）；4px组新渲染新OCR，OCR原始结果 qa/work_tileA/ocr_raw_4px.json。")
    lines.append("- 叠加图：%s、%s；骨架/擦除掩膜：qa/work_tileA/skeleton2_8px.png、erase_mask_8px.png" % (
        Path(payload["overlay_full"]).name, Path(payload["overlay_zoom"]).name))
    lines.append("- 参数表：output/tileA_params2_%s.json/.xlsx" % ts)
    lines.append("- 纯视觉审计：仅render_tile.py经visual_tracer/render.py碰DXF且只输出PNG+render.json；zone/trace2/ocr_tile/bind2/check/truth_eval不import ezdxf、不读DXF实体。")
    with open(config.ROOT / "docs" / "试点报告_tileA.md", "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
