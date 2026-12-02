# -*- coding: utf-8 -*-
"""第五轮分步主入口：按需求v4门控整改后重跑（S1~S7+S4a，每步三层状态）。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_steps5.py tileA
      PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_steps5.py val

v4整改（对照《工程技术需求》v4与GPT第四轮审查）：
- R43：S4a锚点评价改一对一分类指标（anchors.anchor_metrics_one_to_one），
  旧一对多覆盖率停用；S4a不设达标线，只报数，不以覆盖率放行拓扑。
- R41：S4出两份拓扑——正式拓扑（无锚点依赖，trace4.build_formal_topology）
  与候选拓扑（锚点吸附/切段观察，trace4.filter_by_anchors），分开存、
  分开报指标；候选不生成确定边、不覆盖正式。
- R42：S6长度双状态（bind2整改），Q11未确认前只出候选绑定。
- R33：S6输出Connector/Port/Edge三层字段（bind2整改）。
- R44：每步输出程序/人工/项目三层状态，人工层默认未确认，程序不自动填通过；
  S2风险区未确认时正式拓扑只作程序产物并注明门控（R23）。
- R39：requirements.txt四项已按实测版本锁死（本入口不改）。
真值不许改；参数只在config.py。val为观察区，不称独立验证（R32）。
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
import eval5
import ocr_tile
import render3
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


def step_record(name, program_ok, evidence, project_note=None):
    """三层状态记录（需求R44）：程序/人工/项目分开，人工默认未确认。"""
    rec = {
        "step": name,
        "program_status": "完成" if program_ok else "失败",
        "program_evidence": evidence,
        "human_status": "未确认",
        "human_record": None,
        "project_status": project_note or "未冻结门槛，不判达标",
    }
    print("STEP %s 程序=%s 人工=%s 项目=%s | %s" % (
        name, rec["program_status"], rec["human_status"], rec["project_status"],
        evidence), flush=True)
    return rec


def write_excel5(formal, cand, checks_f, metrics_f, out_path):
    """参数表Excel（与JSON同一数据模型R27）：正式拓扑全表+候选拓扑节点段表。"""
    from openpyxl import Workbook
    wb = Workbook()

    def node_sheet(ws, entities):
        ws.append(["机器编号", "图面编号", "类型", "状态", "度数", "像素x", "像素y",
                   "图纸x", "图纸y", "名称", "锚点编号", "锚点吸附", "锚点切弧"])
        for n in entities["nodes"]:
            ws.append([n["machine_id"], n["drawing_label"], n["type"], n["status"],
                       n["degree"], n["px"][0], n["px"][1], n["drawing_xy"][0],
                       n["drawing_xy"][1], n["name"], n.get("anchor_id") or "",
                       bool(n.get("anchor_snapped")), bool(n.get("anchor_cut"))])

    def seg_sheet(ws, entities):
        ws.append(["段编号", "端节点1", "端节点2", "端端口1", "端端口2", "端数",
                   "确定长度", "候选长度值", "标注原文", "长度来源", "长度绑定状态",
                   "OCR识别状态", "长度单位", "段状态", "像素链长"])
        for s in entities["segments"]:
            ends = (s["end_nodes"] + ["", ""])[:2]
            refs = (s.get("end_refs") or []) + [{}, {}]
            ws.append([s["seg_id"], ends[0], ends[1],
                       refs[0].get("port_id") or "", refs[1].get("port_id") or "",
                       s["n_end_nodes"], s["length"], s.get("length_candidate_value"),
                       s.get("length_label_text") or "", s["length_source"],
                       s["length_status"], s.get("length_ocr_status") or "",
                       s["length_unit"], s["status"], s["pixel_chain_len"]])

    ws = wb.active
    ws.title = "节点"
    node_sheet(ws, formal)
    seg_sheet(wb.create_sheet("路径段"), formal)
    ws3 = wb.create_sheet("连接器")
    ws3.append(["连接器ID", "图面编号", "功能名", "包围盒像素", "包围盒图纸", "端口清单", "状态"])
    for c in formal.get("connectors", []):
        ws3.append([c["connector_id"], c["drawing_label"], c["function_name"],
                    json.dumps(c["bbox_px"]), json.dumps(c["bbox_drawing"]),
                    ",".join(c["port_ids"]), c["status"]])
    ws4 = wb.create_sheet("端口")
    ws4.append(["端口ID", "所属连接器", "像素x", "像素y", "图纸x", "图纸y",
                "位置依据", "接入方向deg", "关联边", "状态"])
    for p in formal.get("ports", []):
        ws4.append([p["port_id"], p["connector_id"], p["px"][0], p["px"][1],
                    p["drawing_xy"][0], p["drawing_xy"][1], p["position_basis"],
                    p["direction_deg"], ",".join(p["edge_ids"]), p["status"]])
    ws5 = wb.create_sheet("段上点与待确认")
    ws5.append(["类别", "内容"])
    for o in formal["on_segment"]:
        ws5.append(["段上点", json.dumps(o, ensure_ascii=False)])
    for p in formal["pending"]:
        ws5.append(["待确认", json.dumps(p, ensure_ascii=False)])
    ws6 = wb.create_sheet("校验与指标")
    ws6.append(["项", "结果"])
    for k, v in checks_f.items():
        if k != "node_degrees":
            ws6.append([k, json.dumps(v, ensure_ascii=False)])
    ws6.append(["指标(规范v2,正式拓扑)", json.dumps(
        {k: v for k, v in metrics_f.items()
         if k not in ("node_pairs_position", "node_pairs_complete")}, ensure_ascii=False)])
    node_sheet(wb.create_sheet("候选节点"), cand)
    seg_sheet(wb.create_sheet("候选路径段"), cand)
    wb.save(str(out_path))
    return out_path


def main():
    tile = sys.argv[1] if len(sys.argv) > 1 else "tileA"
    T = TILES[tile]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.BBOX = T["bbox"]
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
    x1, y1, x2, y2 = T["bbox"]
    zx1, zy1, zx2, zy2 = T["zoom_drawing"]
    cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
    cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)
    side = np.hstack([gf[cy1:cy2, cx1:cx2], gg[cy1:cy2, cx1:cx2]])
    s1_png = config.QA_DIR / ("%s_s1_dual_compare5_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(s1_png), side)
    steps.append(step_record("S1", s1_ok,
                             "shape=%s fg_full=%d fg_geom=%d skipped_text=%d compare=%s" % (
                                 gf.shape, fg_full, fg_geom,
                                 meta["text_entities_skipped_in_notext"], s1_png.name)))
    if not s1_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S2 遮表（吃 layout 分区结果，第六轮P0-4）----------
    # 表格矩形与风险区一律来自 layout.json（run_layout6.py 产出），
    # 本步不再自己猜表；layout 缺失则本步程序层失败并停（不回退旧猜表）。
    layout_path = config.QA_DIR / "work_overview" / "layout.json"
    if not layout_path.exists():
        steps.append(step_record(
            "S2", False, "layout.json不存在（先跑 run_layout6.py），不回退猜表"))
        return finish(tile, T, ts, steps, None)
    lay = zone.load_layout(layout_path)
    rects, rect_zone_ids = zone.tables_from_layout(lay, T["bbox"], ppu, gg.shape)
    mask = zone.make_mask(gg.shape, rects)
    risk_rects = [{"risk_id": r["risk_id"], "rect_px": r["bbox_px"],
                   "reason": r["reason"], "human_status": r["status"]}
                  for r in zone.risks_from_layout(lay, T["bbox"], ppu, gg.shape)]
    mask_png = config.QA_DIR / ("%s_mask_overlay5_%s.png" % (T["prefix"], ts))
    zone.save_mask_overlay(gg, mask, rects, mask_png,
                           risks=zone.risks_from_layout(lay, T["bbox"], ppu, gg.shape))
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
    steps.append(step_record("S2", s2_ok,
                             "rects=%d risk_rects=%d(人工未确认，正式拓扑门控) overlay=%s %s" % (
                                 len(rects), len(risk_rects), mask_png.name, regress.strip())))
    if not s2_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S3 骨架 ----------
    fg = trace_tile.binarize(gg, mask=mask)
    fg, n_removed = trace_tile.remove_small(fg, config.MIN_COMPONENT_PX)
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    n_jpx = int(((deg >= 3) & (skel > 0)).sum())
    n_ep = int(((deg == 1) & (skel > 0)).sum())
    skel_vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    skel_vis[skel > 0] = (0, 0, 255)
    skel_png = config.QA_DIR / ("%s_skeleton_overlay5_%s.png" % (T["prefix"], ts))
    cv2.imwrite(str(skel_png), skel_vis)
    cv2.imwrite(str(config.WORK_DIR / "skeleton5_8px.png"), skel)
    s3_stats = {"foreground_px": int((fg > 0).sum()), "removed_small": int(n_removed),
                "skeleton_px": int((skel > 0).sum()), "junction_px": n_jpx, "endpoints": n_ep}
    s3_ok = s3_stats["skeleton_px"] > 0
    steps.append(step_record("S3", s3_ok, "%s overlay=%s" % (s3_stats, skel_png.name)))
    if not s3_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S4a 候选锚点检测+一对一分类评价（R43，只报数不设达标线）----------
    anchor_list, anchor_stats = anchors_mod.detect_anchors(gg, mask=mask, scale=1.0)
    anchor_metrics = anchors_mod.anchor_metrics_one_to_one(
        anchor_list, config.CODE_DIR / T["truth"], T["bbox"], ppu)
    anchor_png = config.QA_DIR / ("%s_anchor_overlay5_%s.png" % (T["prefix"], ts))
    anchors_mod.draw_anchor_overlay(gg, anchor_list, anchor_png,
                                    truth_path=config.CODE_DIR / T["truth"],
                                    bbox=T["bbox"], px_per_unit=ppu)
    anchor_json = config.WORK_DIR / ("anchors5_%s.json" % ts)
    anchor_json.write_text(json.dumps(
        {"anchors": anchor_list, "stats": anchor_stats, "metrics_one_to_one": anchor_metrics},
        ensure_ascii=False, indent=1), encoding="utf-8")
    pc = anchor_metrics["per_class"]
    s4a_ok = anchor_stats["anchors_total"] > 0  # 程序状态只看产物，不看指标达标
    steps.append(step_record("S4a", s4a_ok,
                             "anchors=%d (N=%d TERM=%d IPS=%d C1ignored=%d) 一对一: "
                             "N P=%s R=%s | TERM P=%s R=%s | IPS P=%s R=%s | 检测覆盖率=%s 拓扑可用率=%s overlay=%s" % (
                                 anchor_stats["anchors_total"], anchor_stats["n_circle"],
                                 anchor_stats["term"], anchor_stats["ips"],
                                 anchor_stats["c1_ignored"],
                                 pc["N"]["precision"], pc["N"]["recall"],
                                 pc["TERM"]["precision"], pc["TERM"]["recall"],
                                 pc["IPS"]["precision"], pc["IPS"]["recall"],
                                 anchor_metrics["detection_coverage"],
                                 anchor_metrics["topology_usable_rate"], anchor_png.name)))
    if not s4a_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S4 正式拓扑 + 候选拓扑（R41分开）----------
    tr_raw = trace3.trace3(gg, mask=mask, scale=1.0)
    tr_formal, formal_stats = trace4.build_formal_topology(tr_raw)
    tr_cand, fstats = trace4.filter_by_anchors(tr_raw, anchor_list, gg.shape, scale=1.0)

    def nodes_overlay(tr, out_png):
        vis = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
        for a in tr["arcs"]:
            if a["spur"]:
                continue
            for (yy, xx) in a["pixels"][::3]:
                cv2.circle(vis, (int(xx), int(yy)), 2, (0, 140, 255), -1)
        for n in tr["logical_nodes"]:
            if n["kind"] == "J":
                cv2.circle(vis, (int(n["x"]), int(n["y"])), 12, (255, 0, 0), 3)
        cv2.imwrite(str(out_png), vis)

    nodes_f_png = config.QA_DIR / ("%s_nodes_overlay5_formal_%s.png" % (T["prefix"], ts))
    nodes_c_png = config.QA_DIR / ("%s_nodes_overlay5_candidate_%s.png" % (T["prefix"], ts))
    nodes_overlay(tr_formal, nodes_f_png)
    nodes_overlay(tr_cand, nodes_c_png)
    mid_json = config.WORK_DIR / ("logical5_%s.json" % ts)
    mid_json.write_text(json.dumps(
        {"formal": {"logical_nodes": [{k: v for k, v in n.items() if k != "key"} | {"key": str(n["key"])}
                                      for n in tr_formal["logical_nodes"]],
                    "arcs": [{"keys": [str(k) for k in a["keys"]], "n_px": a["n_px"], "spur": a["spur"]}
                             for a in tr_formal["arcs"]], "stats": formal_stats},
         "candidate": {"logical_nodes": [{k: v for k, v in n.items() if k != "key"} | {"key": str(n["key"])}
                                         for n in tr_cand["logical_nodes"]],
                       "arcs": [{"keys": [str(k) for k in a["keys"]], "n_px": a["n_px"], "spur": a["spur"]}
                                for a in tr_cand["arcs"]], "stats": fstats}},
        ensure_ascii=False, indent=1), encoding="utf-8")
    s4_ok = len(tr_formal["arcs"]) > 0 and len(tr_cand["arcs"]) > 0
    steps.append(step_record("S4", s4_ok,
                             "正式: 弧%d(无锚点依赖) | 候选: 弧%d(过滤前%d 丢%d) snapped=%d splits=%d weak=%d overlays=%s,%s" % (
                                 formal_stats["arcs_total"], fstats["arcs_kept"],
                                 fstats["arcs_before_filter"], fstats["arcs_dropped"],
                                 fstats["anchors_snapped_count"],
                                 len(fstats["term_on_arc_splits"]),
                                 len(fstats["weak_terminal_nodes"]),
                                 nodes_f_png.name, nodes_c_png.name)))
    if not s4_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S5 OCR认字 ----------
    ocr_items = ocr_tile.recognize_with_angle(gf)
    ocr_path = config.WORK_DIR / ("ocr_5_%s.json" % ts)
    ocr_path.write_text(json.dumps(ocr_items, ensure_ascii=False, indent=1), encoding="utf-8")
    s5_ok = len(ocr_items) > 0
    steps.append(step_record("S5", s5_ok, "ocr_items=%d file=%s" % (len(ocr_items), ocr_path.name)))
    if not s5_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S6 绑定（两份拓扑分别绑定）----------
    entities_f = bind2.build_entities2(tr_formal, ocr_items, ppu, table_rects=rects,
                                       topology_kind="正式拓扑")
    entities_c = bind2.build_entities2(tr_cand, ocr_items, ppu, table_rects=rects,
                                       topology_kind="候选拓扑（未确认语义）")
    s6_ok = len(entities_f["nodes"]) > 0 and len(entities_c["nodes"]) > 0
    steps.append(step_record("S6", s6_ok,
                             "正式: nodes=%d segs=%d conn=%d port=%d 长度候选绑定=%d | 候选: nodes=%d segs=%d conn=%d port=%d 长度候选绑定=%d" % (
                                 len(entities_f["nodes"]), len(entities_f["segments"]),
                                 len(entities_f["connectors"]), len(entities_f["ports"]),
                                 entities_f["bind_stats"]["length_candidate_bound"],
                                 len(entities_c["nodes"]), len(entities_c["segments"]),
                                 len(entities_c["connectors"]), len(entities_c["ports"]),
                                 entities_c["bind_stats"]["length_candidate_bound"])))
    if not s6_ok:
        return finish(tile, T, ts, steps, None)

    # ---------- S7 校验+指标+交付（两份分开）----------
    checks_f = check.check_entities(entities_f)
    checks_c = check.check_entities(entities_c)
    evalmod = __import__(T["evalmod"])
    metrics_old_f = evalmod.evaluate(entities_f, ocr_items)
    metrics_old_c = evalmod.evaluate(entities_c, ocr_items)
    metrics_spec_f = eval5.evaluate_spec(entities_f, config.CODE_DIR / T["truth"], ppu)
    metrics_spec_c = eval5.evaluate_spec(entities_c, config.CODE_DIR / T["truth"], ppu,
                                         filter_stats=fstats)
    full_f_png = config.QA_DIR / ("%s_overlay5_formal_full_%s.png" % (T["prefix"], ts))
    zoom_f_png = config.QA_DIR / ("%s_overlay5_formal_zoom_%s_%s.png" % (T["prefix"], T["zoom_name"], ts))
    full_c_png = config.QA_DIR / ("%s_overlay5_candidate_full_%s.png" % (T["prefix"], ts))
    zoom_c_png = config.QA_DIR / ("%s_overlay5_candidate_zoom_%s_%s.png" % (T["prefix"], T["zoom_name"], ts))
    run_pilot2.draw_overlay2(gf, entities_f, full_f_png)
    run_pilot2.draw_overlay2(gf, entities_f, zoom_f_png, crop_px=(cx1, cy1, cx2, cy2))
    run_pilot2.draw_overlay2(gf, entities_c, full_c_png)
    run_pilot2.draw_overlay2(gf, entities_c, zoom_c_png, crop_px=(cx1, cy1, cx2, cy2))
    payload = {
        "generated_at": datetime.now().isoformat(), "round": 5, "tile": tile,
        "provenance": {"render": meta,
                       "ocr": "S5新全图新跑 %s" % ocr_path.name,
                       "mask": "S2无字图新检 rects=%d risk=%d（风险区人工未确认）" % (len(rects), len(risk_rects)),
                       "config": {k: str(v) for k, v in vars(config).items() if k.isupper()},
                       "config_change_vs_round4": "新增ANCHOR_MATCH_TOL_UNITS/ANCHOR_TIE_DIFF_UNITS（一对一评价）；ANCHOR_COVERAGE_MIN停用",
                       "algorithm": "run_steps5 S1~S7+S4a（v4门控：正式/候选双拓扑、长度双状态、三层状态）",
                       "ocr_engine": "rapidocr_onnxruntime (visual_tracer/ocr.py)",
                       "truth": "code/%s（冻结未改）" % T["truth"],
                       "requirements_locked": "Pillow==13.0.0 matplotlib==3.11.2 onnxruntime==1.31.0 scikit-image==0.26.0（R39）"},
        "steps": steps,
        "tables_masked": rects, "risk_rects": risk_rects,
        "s3_stats": s3_stats,
        "anchor_stats": anchor_stats, "anchor_metrics_one_to_one": anchor_metrics,
        "anchors": anchor_list, "anchor_overlay": str(anchor_png),
        "formal_topology": {
            "gate_note": "风险区未逐项人工确认（R23/R44）+Q5/Q6/Q7语义未确认（R41）：正式拓扑仅作程序产物，未经人工工程确认，不得作正式交付。",
            "trace_stats": tr_formal["stats"], "formal_stats": formal_stats,
            "bind_stats": entities_f["bind_stats"], "blob_zones": tr_formal["blob_zones"],
            "nodes": entities_f["nodes"], "segments": entities_f["segments"],
            "connectors": entities_f["connectors"], "ports": entities_f["ports"],
            "on_segment": entities_f["on_segment"], "pending": entities_f["pending"],
            "checks": checks_f, "metrics_old_caliber": metrics_old_f,
            "metrics_spec_caliber": metrics_spec_f,
            "overlay_full": str(full_f_png), "overlay_zoom": str(zoom_f_png)},
        "candidate_topology": {
            "gate_note": "候选拓扑（未确认语义）：锚点吸附/切段仅作观察，不生成确定边，不覆盖正式拓扑（R41）。",
            "trace_stats": tr_cand["stats"], "anchor_filter_stats": fstats,
            "bind_stats": entities_c["bind_stats"], "blob_zones": tr_cand["blob_zones"],
            "nodes": entities_c["nodes"], "segments": entities_c["segments"],
            "connectors": entities_c["connectors"], "ports": entities_c["ports"],
            "on_segment": entities_c["on_segment"], "pending": entities_c["pending"],
            "checks": checks_c, "metrics_old_caliber": metrics_old_c,
            "metrics_spec_caliber": metrics_spec_c,
            "overlay_full": str(full_c_png), "overlay_zoom": str(zoom_c_png)},
    }
    out_json = config.OUT_DIR / ("%s_params5_%s.json" % (T["prefix"], ts))
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_xlsx = config.OUT_DIR / ("%s_params5_%s.xlsx" % (T["prefix"], ts))
    write_excel5(entities_f, entities_c, checks_f, metrics_spec_f, out_xlsx)
    steps.append(step_record("S7", True,
                             "正式 spec: nodeP=%.3f edgeTP=%d FP=%d | 候选 spec: nodeP=%.3f edgeTP=%d FP=%d | %s %s" % (
                                 metrics_spec_f["node_precision"], metrics_spec_f["edge_tp"],
                                 metrics_spec_f["edge_fp_false_connections"],
                                 metrics_spec_c["node_precision"], metrics_spec_c["edge_tp"],
                                 metrics_spec_c["edge_fp_false_connections"],
                                 out_json.name, full_f_png.name),
                             project_note="未冻结门槛，只报变化量，不判达标"))
    payload["steps"] = steps
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return finish(tile, T, ts, steps, payload)


def finish(tile, T, ts, steps, payload):
    print("RESULT tile=%s steps=%s" % (
        tile, [(s["step"], s["program_status"], s["human_status"]) for s in steps]), flush=True)
    if payload is not None:
        append_report(tile, T, ts, payload)
    return payload


def _metrics_lines(tag, mo, ms, n_nodes, n_segs):
    e = mo["errors"]
    L = ["### %s指标（旧口径）" % tag, ""]
    L.append("- 节点精确率 %.3f / 召回率 %.3f（TP=%d FP=%d FN=%d，机器节点%d）" % (
        mo["node_precision"], mo["node_recall"], mo["node_tp"], mo["node_fp"],
        mo["node_fn"], n_nodes))
    L.append("- 边精确率 %.3f / 召回率 %.3f（TP=%d 误连FP=%d FN=%d，可比边=%d，机器边=%d，段%d）" % (
        mo["edge_precision"], mo["edge_recall"], mo["edge_tp"],
        mo["edge_fp_false_connections"], mo["edge_fn"], mo["comparable_truth_edges"],
        mo["machine_edges"], n_segs))
    L.append("- 长度认出率 %.3f（%d/%d）；编号认出率 %.3f（%d/%d）；拒识率(旧口径) %.3f" % (
        mo["length_label_accuracy"], mo["length_hit"], mo["length_total"],
        mo["ocr_label_accuracy"], mo["ocr_label_hit"], mo["ocr_label_total"], mo["refusal_rate"]))
    L.append("")
    L.append("### %s指标（指标规范v2口径）" % tag)
    L.append("")
    L.append("- 节点完整TP=%d（位置匹配%d，编号未识别%d，类型不符%d）P=%.3f R=%.3f" % (
        ms["node_tp"], ms["node_position_matched"],
        ms["errors"]["position_matched_label_missing"],
        ms["errors"]["position_matched_type_bad"], ms["node_precision"], ms["node_recall"]))
    L.append("- 边TP=%d FP=%d FN=%d（端点对+走向；走错路%d处）P=%.3f R=%.3f" % (
        ms["edge_tp"], ms["edge_fp_false_connections"], ms["edge_fn"],
        len(ms["errors"]["wrong_route_edges"]), ms["edge_precision"], ms["edge_recall"]))
    L.append("- 长度认出%d/%d，候选绑对%d（可绑真值边%d）；编号认出%d/%d，绑对%d" % (
        ms["length_hit"], ms["length_total"], ms["length_bound"], ms["length_edges_total"],
        ms["ocr_label_hit"], ms["ocr_label_total"], ms["ocr_label_bound"]))
    r = ms["refusal_truth_denominator"]
    L.append("- 拒识率(真值分母)：节点%.3f 边%.3f 长度%.3f 编号%.3f；机器侧待确认比例%.3f" % (
        r["node"], r["edge"], r["length"], r["label"], ms["machine_pending_ratio"]))
    g = ms["gates"]
    L.append("- 双门槛量：自动通过边%d条其中误连%d（率%s），自动通过覆盖率%.3f（门槛数值未冻结，只报量）" % (
        g["auto_edges"], g["auto_fp"], g["auto_edge_false_rate"], g["auto_coverage"]))
    L.append("- 漏检真值节点：%s；长度未认出：%s；编号未认出：%s" % (
        "、".join(ms["errors"]["missed_truth_nodes"]) or "无",
        "、".join(ms["errors"]["length_labels_missed"]) or "无",
        "、".join(ms["errors"]["ocr_labels_missed"]) or "无"))
    L.append("")
    return L


def append_report(tile, T, ts, payload):
    """追加第五轮（代码整改）章节：tileA进试点报告，val进验证报告。"""
    am = payload["anchor_metrics_one_to_one"]
    ft, ct = payload["formal_topology"], payload["candidate_topology"]
    L = ["", "## 第五轮：代码整改（需求v4门控，分步S1~S7+S4a，%s，运行时间戳 %s）" % (
        datetime.now().strftime("%Y-%m-%d %H:%M"), ts), ""]
    L.append("真值未改。本轮按需求v4整改代码后重跑，口径与第四轮不同，**不可直接比**："
             "第四轮指标是锚点参与拓扑的候选拓扑观察（一对多覆盖率旧口径）；本轮正式拓扑"
             "不用锚点、候选拓扑单独报，锚点改一对一分类指标，长度只出候选绑定。"
             "整改项：R43一对一锚点评价、R41正式/候选双拓扑、R42长度双状态、"
             "R33 Connector/Port/Edge三层字段、R44三层状态、R39依赖锁死。")
    L.append("")
    L.append("### 分步三层状态")
    L.append("")
    L.append("| 步 | 程序 | 人工 | 项目 | 证据 |")
    L.append("|---|---|---|---|---|")
    for s in payload["steps"]:
        L.append("| %s | %s | %s | %s | %s |" % (
            s["step"], s["program_status"], s["human_status"], s["project_status"],
            s["program_evidence"]))
    L.append("")
    L.append("### S4a候选锚点一对一分类指标（R43）")
    L.append("")
    L.append("| 类 | TP | FP | FN | 精确率 | 召回率 | 真值数 | 候选数 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for cls in ("N", "TERM", "IPS"):
        c = am["per_class"][cls]
        L.append("| %s | %d | %d | %d | %s | %s | %d | %d |" % (
            cls, c["tp"], c["fp"], c["fn"], c["precision"], c["recall"],
            c["truth_total"], c["anchor_total"]))
    L.append("")
    L.append("- 检测覆盖率（一对一召回）%s；拓扑可用率 %s（已确认候选%d个，语义未确认时为0属正常）" % (
        am["detection_coverage"], am["topology_usable_rate"], am["confirmed_anchor_count"]))
    L.append("- 误检锚点：%s" % ("、".join(am["false_positives"]) or "无"))
    L.append("- 重复检测：%s" % ("；".join(
        "%s<-%s" % (d["truth_label"], ",".join(a["anchor_id"] for a in d["anchors"]))
        for d in am["duplicates"]) or "无"))
    L.append("- 类别判错：%s" % ("；".join(
        "%s(%s)->%s(%s)" % (e["anchor_id"], e["anchor_kind"], e["truth_label"], e["truth_cls"])
        for e in am["category_errors"]) or "无"))
    L.append("- 并列冲突（待确认不配）：%d处；漏检真值锚点：%s" % (
        len(am["conflicts_pending"]), "、".join(am["missed_truth"]) or "无"))
    ate = ct["metrics_spec_caliber"]["anchor_topology_errors"]
    L.append("- 候选拓扑错误吸附%d处、错误切段%d处（独立清单见参数表JSON）" % (
        ate["wrong_snap_count"], ate["wrong_cut_count"]))
    L.append("- 锚点叠加图：%s（蓝=N圆 红=⊙ 绿=IPS 黄十字=真值关键节点）" % Path(payload["anchor_overlay"]).name)
    L.append("")
    L += _metrics_lines("正式拓扑", ft["metrics_old_caliber"], ft["metrics_spec_caliber"],
                        len(ft["nodes"]), len(ft["segments"]))
    L += _metrics_lines("候选拓扑（未确认语义）", ct["metrics_old_caliber"],
                        ct["metrics_spec_caliber"], len(ct["nodes"]), len(ct["segments"]))
    L.append("### 三层模型与长度状态")
    L.append("")
    L.append("- 正式拓扑：Connector %d个、Port %d个（位置依据待确认，关联边不标确定）；"
             "长度候选绑定%d段，确定段长0段（Q11未确认，R42）。" % (
                 len(ft["connectors"]), len(ft["ports"]),
                 ft["bind_stats"]["length_candidate_bound"]))
    L.append("- 候选拓扑：Connector %d个、Port %d个；长度候选绑定%d段。" % (
        len(ct["connectors"]), len(ct["ports"]), ct["bind_stats"]["length_candidate_bound"]))
    L.append("- 正式拓扑门控：%s" % ft["gate_note"])
    L.append("")
    L.append("### 校验与产物")
    for tag, blk in (("正式", ft), ("候选", ct)):
        L.append("- %s校验：" % tag)
        for k, v in blk["checks"].items():
            if k == "node_degrees":
                continue
            L.append("  - %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:250]))
    L.append("- 叠加图：正式 %s、%s；候选 %s、%s" % (
        Path(ft["overlay_full"]).name, Path(ft["overlay_zoom"]).name,
        Path(ct["overlay_full"]).name, Path(ct["overlay_zoom"]).name))
    L.append("- 参数表：output/%s_params5_%s.json/.xlsx（正式+候选双拓扑）" % (T["prefix"], ts))
    L.append("- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；zone/anchors/trace3/trace4/ocr_tile/bind2/check/eval5不import ezdxf。")
    target = config.ROOT / "docs" / ("试点报告_tileA.md" if tile == "tileA" else "验证报告_独立区.md")
    with open(target, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
