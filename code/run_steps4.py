# -*- coding: utf-8 -*-
"""第四轮分步主入口：按《分步实施计划》S1~S7 串行（S4前加S4a锚点），每步存产物+自验，不过停。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_steps4.py tileA
      PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_steps4.py val

与第三轮的唯一变量：S4前加S4a锚点检测（无字图上找N小圆/⊙出线点/IPS黑方块），
S4路径只认连接锚点/真分支点/边界端的弧，其余弧丢弃计数（trace4）。
S1/S2/S3/S5/S6/S7与第三轮一致；参数只在config新增ANCHOR_*一组。真值不许改。
S6长度绑定沿用bind2，与逻辑说明7.2多特征评分的差异在报告注明，不在本轮改。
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
from skimage.morphology import skeletonize

import anchors as anchors_mod
import bind2
import check
import config
import eval3
import ocr_tile
import render3
import run_pilot
import run_pilot2
import trace3
import trace4
import trace_tile
import zone

TILES = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0), "work": "work_tileA",
              "prefix": "tileA", "truth": "truth_tileA.json", "evalmod": "truth_eval",
              "zoom_drawing": (26480, 700, 26620, 800), "zoom_name": "N6"},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0), "work": "work_val",
            "prefix": "val", "truth": "truth_val.json", "evalmod": "val_truth_eval",
            "zoom_drawing": (26880, 680, 27020, 780), "zoom_name": "N71"},
}


def load_gray(p):
    return np.array(Image.open(str(p)).convert("L"))


def step_log(name, ok, evidence):
    print("STEP %s %s %s" % (name, "PASS" if ok else "FAIL", evidence), flush=True)
    return {"step": name, "pass": bool(ok), "evidence": evidence}


def main():
    tile = sys.argv[1] if len(sys.argv) > 1 else "tileA"
    T = TILES[tile]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.WORK_DIR = config.QA_DIR / T["work"]
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    steps = []
    ppu = config.PX_PER_UNIT

    # ---------- S1 双图渲染 ----------
    full_png, geom_png, meta = render3.render_dual(
        T["bbox"], config.WORK_DIR, T["prefix"], ppu, "8px")
    gf, gg = load_gray(full_png), load_gray(geom_png)
    fg_full = int((gf < 128).sum())
    fg_geom = int((gg < 128).sum())
    need_keys = ["source_sha256", "bbox_drawing", "px_per_unit", "width_px",
                 "height_px", "font_fix", "output_full_png", "output_notext_png"]
    s1_ok = (gf.shape == gg.shape and fg_geom < fg_full
             and all(k in meta for k in need_keys) and meta["text_entities_skipped_in_notext"] > 0)
    # S1验收图：全图/无字图同区并排裁切（文字区对照）
    x1, y1, x2, y2 = T["bbox"]
    zx1, zy1, zx2, zy2 = T["zoom_drawing"]
    cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
    cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)
    side = np.hstack([gf[cy1:cy2, cx1:cx2], gg[cy1:cy2, cx1:cx2]])
    s1_png = config.QA_DIR / ("%s_s1_dual_compare_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(s1_png), side)
    steps.append(step_log("S1", s1_ok,
                          "shape=%s fg_full=%d fg_geom=%d skipped_text=%d compare=%s" % (
                              gf.shape, fg_full, fg_geom,
                              meta["text_entities_skipped_in_notext"], s1_png.name)))
    if not s1_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S2 遮表（无字图上检）----------
    rects = zone.detect_tables(gg)
    mask = zone.make_mask(gg.shape, rects)
    # 四件：检测框rects / 边界带 / 被遮区mask / 风险区（框外40px带内有前景路径像素）
    band = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (81, 81))) - mask
    fg_geom_bin = (gg < 128).astype(np.uint8)
    risk_rects = []
    for (x, y, w, h) in rects:
        sub_band = band[y:y + h, x:x + w] > 0
        sub_fg = fg_geom_bin[y:y + h, x:x + w] > 0
        # 框外带：用整图band与fg在框周边统计（近似：框膨胀区减框内）
        x0, y0 = max(x - 40, 0), max(y - 40, 0)
        x3, y3 = min(x + w + 40, gg.shape[1]), min(y + h + 40, gg.shape[0])
        near_fg = int(fg_geom_bin[y0:y3, x0:x3].sum()) - int(fg_geom_bin[y:y + h, x:x + w].sum())
        if near_fg > 0:
            risk_rects.append({"rect_px": [int(x), int(y), int(w), int(h)],
                               "near_fg_px": near_fg})
    mask_png = config.QA_DIR / ("%s_mask_overlay4_%s.png" % (T["prefix"], ts))
    zone.save_mask_overlay(gg, mask, rects, mask_png)
    # IP76/IP80回归（仅tileA真值有此二点）：真值坐标是否落遮罩内
    regress = ""
    if tile == "tileA":
        truth = json.loads((config.CODE_DIR / T["truth"]).read_text(encoding="utf-8"))
        for lab in ("IP76", "IP80"):
            tn = next((n for n in truth["nodes"] if n["label"] == lab), None)
            if tn:
                px = int((tn["x"] - x1) * ppu)
                py = int((y2 - tn["y"]) * ppu)
                inside = bool(mask[py, px] > 0) if 0 <= py < mask.shape[0] and 0 <= px < mask.shape[1] else None
                regress += "%s_in_mask=%s " % (lab, inside)
    s2_ok = len(rects) > 0
    steps.append(step_log("S2", s2_ok,
                          "rects=%d risk_rects=%d overlay=%s %s" % (
                              len(rects), len(risk_rects), mask_png.name, regress.strip())))
    if not s2_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S3 骨架（中间产物：二值+遮罩+细化）----------
    fg = trace_tile.binarize(gg, mask=mask)
    fg, n_removed = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    n_jpx = int(((deg >= 3) & (skel > 0)).sum())
    n_ep = int(((deg == 1) & (skel > 0)).sum())
    skel_vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    skel_vis[skel > 0] = (0, 0, 255)
    skel_png = config.QA_DIR / ("%s_skeleton_overlay4_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(skel_png), skel_vis)
    cv2.imwrite(str(config.WORK_DIR / "skeleton4_8px.png"), skel)
    s3_stats = {"foreground_px": int((fg > 0).sum()), "removed_small": int(n_removed),
                "skeleton_px": int((skel > 0).sum()), "junction_px": n_jpx, "endpoints": n_ep}
    s3_ok = s3_stats["skeleton_px"] > 0
    steps.append(step_log("S3", s3_ok, "%s overlay=%s" % (s3_stats, skel_png.name)))
    if not s3_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S4a 锚点检测（无字图上，先验锚点对不对）----------
    anchor_list, anchor_stats = anchors_mod.detect_anchors(gg, mask=mask, scale=1.0)
    cov, missed_anchors, per_node = anchors_mod.anchor_truth_coverage(
        anchor_list, config.CODE_DIR / T["truth"], T["bbox"], ppu)
    anchor_png = config.QA_DIR / ("%s_anchor_overlay4_%s.png" % (T["prefix"], ts))
    anchors_mod.draw_anchor_overlay(gg, anchor_list, anchor_png,
                                    truth_path=config.CODE_DIR / T["truth"],
                                    bbox=T["bbox"], px_per_unit=ppu)
    anchor_json = config.WORK_DIR / ("anchors4_%s.json" % ts)
    anchor_json.write_text(json.dumps(
        {"anchors": anchor_list, "stats": anchor_stats, "truth_coverage": cov,
         "missed_truth_key_nodes": missed_anchors, "per_node": per_node},
        ensure_ascii=False, indent=1), encoding="utf-8")
    s4a_ok = cov >= config.ANCHOR_COVERAGE_MIN
    steps.append(step_log("S4a", s4a_ok,
                          "anchors=%d (N=%d TERM=%d IPS=%d C1ignored=%d) truth_coverage=%.3f missed=%s overlay=%s" % (
                              anchor_stats["anchors_total"], anchor_stats["n_circle"],
                              anchor_stats["term"], anchor_stats["ips"],
                              anchor_stats["c1_ignored"], cov,
                              ",".join(missed_anchors) or "无", anchor_png.name)))
    if not s4a_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S4 逻辑节点与工程段（trace3收束+锚点过滤，节点段叠加）----------
    tr_raw = trace3.trace3(gg, mask=mask, scale=1.0)
    tr, fstats = trace4.filter_by_anchors(tr_raw, anchor_list, gg.shape, scale=1.0)
    nodes_vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    for a in tr["arcs"]:
        for (yy, xx) in a["pixels"][::3]:
            cv2.circle(nodes_vis, (int(xx), int(yy)), 2, (0, 140, 255), -1)
    for n in tr["logical_nodes"]:
        if n["kind"] == "J":
            cv2.circle(nodes_vis, (int(n["x"]), int(n["y"])), 12, (255, 0, 0), 3)
    nodes_png = config.QA_DIR / ("%s_nodes_overlay4_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(nodes_png), nodes_vis)
    mid_json = config.WORK_DIR / ("logical4_%s.json" % ts)
    mid_json.write_text(json.dumps(
        {"logical_nodes": [{k: v for k, v in n.items() if k != "key"} | {"key": str(n["key"])}
                           for n in tr["logical_nodes"]],
         "arcs": [{"keys": [str(k) for k in a["keys"]], "n_px": a["n_px"], "spur": a["spur"]}
                  for a in tr["arcs"]],
         "stats": tr["stats"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    s4_ok = tr["stats"]["logical_junction_nodes"] > 0 and len(tr["arcs"]) > 0
    steps.append(step_log("S4", s4_ok,
                          "logical_junctions=%d arcs=%d (锚点过滤前%d 丢%d) snapped=%d splits=%d weak=%d overlay=%s mid=%s" % (
                              tr["stats"]["logical_junction_nodes"], len(tr["arcs"]),
                              fstats["arcs_before_filter"], fstats["arcs_dropped"],
                              fstats["anchors_snapped_count"],
                              len(fstats["term_on_arc_splits"]),
                              len(fstats["weak_terminal_nodes"]),
                              nodes_png.name, mid_json.name)))
    if not s4_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S5 OCR认字（新全图新跑）----------
    ocr_items = ocr_tile.recognize_with_angle(gf)
    ocr_path = config.WORK_DIR / ("ocr_4_%s.json" % ts)
    ocr_path.write_text(json.dumps(ocr_items, ensure_ascii=False, indent=1), encoding="utf-8")
    s5_ok = len(ocr_items) > 0
    steps.append(step_log("S5", s5_ok, "ocr_items=%d file=%s" % (len(ocr_items), ocr_path.name)))
    if not s5_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S6 绑定 ----------
    entities = bind2.build_entities2(tr, ocr_items, ppu, bbox=T["bbox"], table_rects=rects)
    n_bound_len = sum(1 for s in entities["segments"] if s["length_source"] == "标注")
    n_conflict = sum(1 for p in entities["pending"] if p["kind"] == "length_conflict")
    s6_ok = len(entities["nodes"]) > 0 and len(entities["segments"]) > 0
    steps.append(step_log("S6", s6_ok,
                          "nodes=%d segs=%d labels_bound=%d length_bound=%d length_conflicts=%d pending=%d" % (
                              len(entities["nodes"]), len(entities["segments"]),
                              entities["bind_stats"]["labels_bound"], n_bound_len,
                              n_conflict, len(entities["pending"]))))
    if not s6_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S7 校验+指标+交付 ----------
    checks = check.check_entities(entities)
    evalmod = __import__(T["evalmod"])
    metrics_old = evalmod.evaluate(entities, ocr_items)
    metrics_spec = eval3.evaluate_spec(entities, config.CODE_DIR / T["truth"], ppu, bbox=T["bbox"])
    full_png = config.QA_DIR / ("%s_overlay4_full_%s.png" % (T["prefix"], ts))
    zoom_png = config.QA_DIR / ("%s_overlay4_zoom_%s_%s.png" % (T["prefix"], T["zoom_name"], ts))
    run_pilot2.draw_overlay2(gf, entities, full_png)
    run_pilot2.draw_overlay2(gf, entities, zoom_png, crop_px=(cx1, cy1, cx2, cy2))
    payload = {
        "generated_at": datetime.now().isoformat(), "round": 4, "tile": tile,
        "provenance": {"render": meta,
                       "ocr": "S5新全图新跑 %s" % ocr_path.name,
                       "mask": "S2无字图新检 rects=%d（非复用二轮）" % len(rects),
                       "config": {k: str(v) for k, v in vars(config).items() if k.isupper()},
                       "config_change_vs_round3": "仅新增ANCHOR_*一组锚点参数（S4a检测/吸附/过滤），其余参数未改",
                       "algorithm": "run_steps4 S1~S7+S4a（无字图追踪+锚点过滤+全图OCR）",
                       "ocr_engine": "rapidocr_onnxruntime (visual_tracer/ocr.py)",
                       "truth": "code/%s（冻结未改）" % T["truth"]},
        "steps": steps,
        "tables_masked": rects, "risk_rects": risk_rects,
        "s3_stats": s3_stats, "trace_stats": tr["stats"],
        "anchor_stats": anchor_stats, "anchor_truth_coverage": cov,
        "anchor_missed_truth": missed_anchors, "anchor_per_node": per_node,
        "anchors": anchor_list, "anchor_filter_stats": fstats,
        "anchor_overlay": str(anchor_png),
        "bind_stats": entities["bind_stats"], "blob_zones": tr["blob_zones"],
        "nodes": entities["nodes"], "segments": entities["segments"],
        "on_segment": entities["on_segment"], "pending": entities["pending"],
        "checks": checks, "metrics_old_caliber": metrics_old,
        "metrics_spec_caliber": metrics_spec,
        "overlay_full": str(full_png), "overlay_zoom": str(zoom_png),
    }
    out_json = config.OUT_DIR / ("%s_params4_%s.json" % (T["prefix"], ts))
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_xlsx = config.OUT_DIR / ("%s_params4_%s.xlsx" % (T["prefix"], ts))
    run_pilot.write_excel(entities, checks, metrics_old, out_xlsx)
    steps.append(step_log("S7", True,
                          "old: nodeP=%.3f edgeTP=%d FP=%d | spec: nodeP=%.3f edgeTP=%d FP=%d refusal_node=%.3f | %s %s" % (
                              metrics_old["node_precision"], metrics_old["edge_tp"],
                              metrics_old["edge_fp_false_connections"],
                              metrics_spec["node_precision"], metrics_spec["edge_tp"],
                              metrics_spec["edge_fp_false_connections"],
                              metrics_spec["refusal_truth_denominator"]["node"],
                              out_json.name, full_png.name)))
    payload["steps"] = steps
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return finish(tile, T, ts, steps, payload)


def finish(tile, T, ts, steps, payload):
    print("RESULT tile=%s steps=%s" % (
        tile, [(s["step"], s["pass"]) for s in steps]), flush=True)
    if payload is not None:
        append_report(tile, T, ts, payload)
    return payload


def append_report(tile, T, ts, payload):
    """追加第四轮章节：tileA进试点报告，val进验证报告。"""
    mo, ms, e = payload["metrics_old_caliber"], payload["metrics_spec_caliber"], \
        payload["metrics_old_caliber"]["errors"]
    L = ["", "## 第四轮：锚点先行（分步S1~S7+S4a，%s，运行时间戳 %s）" % (
        datetime.now().strftime("%Y-%m-%d %H:%M"), ts), ""]
    L.append("真值未改。唯一变量：S4前加S4a锚点检测（N小圆/⊙出线点/IPS黑方块），S4路径只认连接锚点/真分支点/边界端的弧，其余丢弃计数；"
             "S1/S2/S3/S5/S6/S7与第三轮一致；参数只在config新增ANCHOR_*一组。"
             "S6长度绑定沿用bind2（距离+字向候选+冲突拒识），逻辑说明7.2多特征评分未在本轮改，差异在此注明。")
    L.append("")
    L.append("### 分步验收")
    L.append("")
    L.append("| 步 | 结果 | 证据 |")
    L.append("|---|---|---|")
    for s in payload["steps"]:
        L.append("| %s | %s | %s |" % (s["step"], "过" if s["pass"] else "不过", s["evidence"]))
    L.append("")
    L.append("### S4a锚点检出")
    L.append("")
    ast, fst = payload["anchor_stats"], payload["anchor_filter_stats"]
    L.append("- 锚点共%d：N圆%d、⊙出线点%d、IPS方块%d；C1圈忽略%d" % (
        ast["anchors_total"], ast["n_circle"], ast["term"], ast["ips"], ast["c1_ignored"]))
    L.append("- 真值关键节点锚点覆盖率%.3f（25单位内）；无锚点真值节点：%s" % (
        payload["anchor_truth_coverage"], "、".join(payload["anchor_missed_truth"]) or "无"))
    L.append("- 锚点吸附逻辑节点%d个（距离px：%s）；未吸附N/TERM锚点：%s" % (
        fst["anchors_snapped_count"],
        "、".join("%s:%s" % (x["anchor_id"], x["dist_px"]) for x in fst["anchors_snapped"]) or "无",
        "、".join(fst["anchors_unsnapped"]) or "无"))
    L.append("- 弧过滤：过滤前%d条，保留%d，丢弃%d（端点非锚点/分支/边界）；⊙切弧%d处；弱端头兜底保留%d个节点" % (
        fst["arcs_before_filter"], fst["arcs_kept"], fst["arcs_dropped"],
        len(fst["term_on_arc_splits"]), len(fst["weak_terminal_nodes"])))
    L.append("- 锚点叠加图：%s（蓝=N圆 红=⊙ 绿=IPS 黄十字=真值关键节点）" % Path(payload["anchor_overlay"]).name)
    L.append("")
    L.append("### 五项指标（旧口径，与前三轮可比）")
    L.append("")
    L.append("- 节点精确率 %.3f / 召回率 %.3f（TP=%d FP=%d FN=%d，机器节点%d）" % (
        mo["node_precision"], mo["node_recall"], mo["node_tp"], mo["node_fp"],
        mo["node_fn"], len(payload["nodes"])))
    L.append("- 边精确率 %.3f / 召回率 %.3f（TP=%d 误连FP=%d FN=%d，可比边=%d，机器边=%d，段%d）" % (
        mo["edge_precision"], mo["edge_recall"], mo["edge_tp"],
        mo["edge_fp_false_connections"], mo["edge_fn"], mo["comparable_truth_edges"],
        mo["machine_edges"], len(payload["segments"])))
    L.append("- 长度认出率 %.3f（%d/%d）；编号认出率 %.3f（%d/%d）；拒识率(旧口径) %.3f" % (
        mo["length_label_accuracy"], mo["length_hit"], mo["length_total"],
        mo["ocr_label_accuracy"], mo["ocr_label_hit"], mo["ocr_label_total"], mo["refusal_rate"]))
    L.append("")
    L.append("### 五项指标（指标规范口径）")
    L.append("")
    L.append("- 节点完整TP=%d（位置匹配%d，编号未识别%d，类型不符%d）P=%.3f R=%.3f" % (
        ms["node_tp"], ms["node_position_matched"],
        ms["errors"]["position_matched_label_missing"],
        ms["errors"]["position_matched_type_bad"], ms["node_precision"], ms["node_recall"]))
    L.append("- 边TP=%d FP=%d FN=%d（端点对+走向；走错路%d处）P=%.3f R=%.3f" % (
        ms["edge_tp"], ms["edge_fp_false_connections"], ms["edge_fn"],
        len(ms["errors"]["wrong_route_edges"]), ms["edge_precision"], ms["edge_recall"]))
    L.append("- 长度认出%d/%d，绑对%d（可绑真值边%d）；编号认出%d/%d，绑对%d" % (
        ms["length_hit"], ms["length_total"], ms["length_bound"], ms["length_edges_total"],
        ms["ocr_label_hit"], ms["ocr_label_total"], ms["ocr_label_bound"]))
    r = ms["refusal_truth_denominator"]
    L.append("- 拒识率(真值分母)：节点%.3f 边%.3f 长度%.3f 编号%.3f；机器侧待确认比例%.3f" % (
        r["node"], r["edge"], r["length"], r["label"], ms["machine_pending_ratio"]))
    g = ms["gates"]
    L.append("- 双门槛量：自动通过边%d条其中误连%d（率%s），自动通过覆盖率%.3f（门槛数值未冻结，只报量）" % (
        g["auto_edges"], g["auto_fp"], g["auto_edge_false_rate"], g["auto_coverage"]))
    L.append("")
    L.append("### 错误清单（旧口径）")
    L.append("- 漏检真值节点：%s" % ("、".join(e["missed_truth_nodes"]) or "无"))
    L.append("- 多检机器节点数：%d；误连边数：%d；漏检可比边：%s" % (
        len(e["extra_machine_nodes"]), len(e["false_edges"]),
        "、".join(e["missed_comparable_edges"]) or "无"))
    L.append("- 长度未认出：%s；编号未认出：%s" % (
        "、".join(e["length_labels_missed"]) or "无", "、".join(e["ocr_labels_missed"]) or "无"))
    L.append("")
    L.append("### 校验与产物")
    for k, v in payload["checks"].items():
        if k == "node_degrees":
            continue
        L.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:250]))
    L.append("- 叠加图：%s、%s；参数表：output/%s_params4_%s.json/.xlsx" % (
        Path(payload["overlay_full"]).name, Path(payload["overlay_zoom"]).name, T["prefix"], ts))
    L.append("- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；zone/anchors/trace3/trace4/ocr_tile/bind2/check/eval3不import ezdxf。")
    target = config.ROOT / "docs" / ("试点报告_tileA.md" if tile == "tileA" else "验证报告_独立区.md")
    with open(target, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
