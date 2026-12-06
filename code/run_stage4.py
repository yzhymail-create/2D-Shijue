# -*- coding: utf-8 -*-
"""第六轮阶段4入口：长度绑定（GPT第五轮复审P1-3）。

上游复用阶段3产物（output/<tile>_params6_<stage3ts>.json 的正式/候选
双拓扑、S1全图、S5基线OCR、layout表矩形），只重跑：
- S5b 旋转OCR（ocr_rot：段方向多角度整图旋转复认+合并去重）；
- S6b 长度多特征打分绑定（bind3；编号绑定与节点/段拓扑沿用阶段3，
  因逻辑弧像素链未落盘、无法无损重建S4，报告注明）；
- S7  校验+双口径指标（check/eval5/旧口径eval）+叠加图+参数表。
Q11未确认：长度确定值恒None，只出候选绑定（R42）。真值不许改。

用法：PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_stage4.py tileA
      PYTHONPATH=/home/hatch/workspace/.pylibs python3 run_stage4.py val
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from PIL import Image

import bind as bind1
import bind3
import check
import config
import eval5
import ocr_rot

# 以下三件（TILES/step_record/write_excel5）复制自run_steps5.py：
# 本入口只需这三件，而run_steps5顶层import skimage/scipy，
# 沙箱环境C扩展缺失时导不进来，故自包含复制（逻辑与原处一致）。
TILES = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0), "work": "work_tileA",
              "prefix": "tileA", "truth": "truth_tileA.json", "evalmod": "truth_eval",
              "zoom_drawing": (26480, 700, 26620, 800), "zoom_name": "N6"},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0), "work": "work_val",
            "prefix": "val", "truth": "truth_val.json", "evalmod": "val_truth_eval",
            "zoom_drawing": (26880, 680, 27020, 780), "zoom_name": "N71"},
}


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
    ws3.append(["连接器ID", "图面编号", "功能名", "功能名状态", "包围盒像素", "包围盒图纸", "端口清单", "状态"])
    for c in formal.get("connectors", []):
        ws3.append([c["connector_id"], c["drawing_label"], c["function_name"],
                    c.get("function_name_status", "未识别"),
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

STAGE3 = {
    "tileA": {"payload": "tileA_params6_20261202_070855.json",
              "ocr": "ocr_5_20261202_070855.json", "full": "tileA_full_8px.png"},
    "val": {"payload": "val_params6_20261202_071115.json",
            "ocr": "ocr_5_20261202_071115.json", "full": "val_full_8px.png"},
}
OLD_LEN_PENDING_KINDS = ("length_conflict", "ocr_low_conf_int")


def load_gray(p):
    return np.array(Image.open(str(p)).convert("L"))


def draw_length_overlay(gf, entities, bind_stats, out_png, crop_px=None):
    """叠加图：段路径橙、INT框（绿=候选绑定 红=冲突 灰=未绑）、绑定线品红。"""
    vis = cv2.cvtColor(gf, cv2.COLOR_GRAY2BGR)
    for s in entities["segments"]:
        pts = s.get("path_px") or []
        for i in range(len(pts) - 1):
            cv2.line(vis, (int(pts[i][0]), int(pts[i][1])),
                     (int(pts[i + 1][0]), int(pts[i + 1][1])), (0, 140, 255), 2)
    chosen_centers = {}
    for s in entities["segments"]:
        for c in s.get("length_candidates") or []:
            if c.get("chosen_for_this_seg"):
                xs = [q[0] for q in c["text_box"]]
                ys = [q[1] for q in c["text_box"]]
                chosen_centers[(round(sum(xs) / 4), round(sum(ys) / 4))] = (s, c)
    for it in entities["ocr_classified"]:
        if it["category"] != "INT":
            continue
        box = np.array(it["box4"], dtype=np.int32)
        key = (round(it["cx"]), round(it["cy"]))
        hit = chosen_centers.get(key)
        if hit and hit[0]["length_status"] == "候选绑定":
            color, tag = (0, 180, 0), "B"
        elif hit:
            color, tag = (0, 0, 255), "C"
        else:
            color, tag = (150, 150, 150), "-"
        cv2.polylines(vis, [box], True, color, 3)
        cv2.putText(vis, "%s%s" % (tag, it["normalized"]),
                    (int(it["cx"]) + 6, int(it["cy"]) - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
        if hit and hit[0]["length_status"] == "候选绑定":
            s = hit[0]
            _, _, _, _, near = bind3.point_to_path(it["cx"], it["cy"], s["path_px"])
            cv2.line(vis, (int(it["cx"]), int(it["cy"])), (int(near[0]), int(near[1])),
                     (255, 0, 255), 3)
            cv2.circle(vis, (int(near[0]), int(near[1])), 8, (255, 0, 255), -1)
    if crop_px:
        x1, y1, x2, y2 = crop_px
        vis = vis[y1:y2, x1:x2]
    cv2.imwrite(str(out_png), vis)


def main():
    tile = sys.argv[1] if len(sys.argv) > 1 else "tileA"
    T = TILES[tile]
    S3 = STAGE3[tile]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.BBOX = T["bbox"]
    config.WORK_DIR = config.QA_DIR / T["work"]
    ppu = config.PX_PER_UNIT
    steps = []

    payload3 = json.loads((config.OUT_DIR / S3["payload"]).read_text(encoding="utf-8"))
    gf = load_gray(config.WORK_DIR / S3["full"])
    base_ocr = json.loads((config.WORK_DIR / S3["ocr"]).read_text(encoding="utf-8"))
    rects = [tuple(r) for r in payload3["tables_masked"]]

    # ---------- S5b 旋转OCR ----------
    segs_all = (payload3["formal_topology"]["segments"]
                + payload3["candidate_topology"]["segments"])
    angles, dir_hist = ocr_rot.segment_rotation_angles(segs_all)
    if "--reuse-ocr" in sys.argv:
        cands = sorted(config.WORK_DIR.glob("ocr_7_*.json"))
        ocr_path = cands[-1]
        merged_ocr = json.loads(ocr_path.read_text(encoding="utf-8"))
        from collections import Counter as _Counter
        ocr_stats = {"angles_run": angles,
                     "items_per_angle": {str(int(k)): v for k, v in
                                         _Counter(it.get("source_rot_deg", 0.0)
                                                  for it in merged_ocr).items()},
                     "merged_total": len(merged_ocr), "dedupe_groups_multi": -1,
                     "dropped_same_text": [], "dropped_diff_text": [],
                     "reused_ocr_file": str(ocr_path)}
        print("reuse OCR file %s items=%d" % (ocr_path.name, len(merged_ocr)), flush=True)
    else:
        merged_ocr, ocr_stats = ocr_rot.recognize_rotated(gf, angles, base_ocr)
        ocr_path = config.WORK_DIR / ("ocr_7_%s.json" % ts)
        ocr_path.write_text(json.dumps(merged_ocr, ensure_ascii=False, indent=1), encoding="utf-8")
    classified = []
    for it in merged_ocr:
        cat, norm = bind1.classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    steps.append(step_record(
        "S5b", len(merged_ocr) > 0,
        "angles=%s items=%d file=%s dedupe_multi=%d dropped_same=%d dropped_diff=%d" % (
            angles, len(merged_ocr), ocr_path.name, ocr_stats["dedupe_groups_multi"],
            len(ocr_stats["dropped_same_text"]), len(ocr_stats["dropped_diff_text"]))))

    # ---------- S6b/S7 两份拓扑分别重绑长度+评价 ----------
    x1, y1, x2, y2 = T["bbox"]
    zx1, zy1, zx2, zy2 = T["zoom_drawing"]
    crop = (int((zx1 - x1) * ppu), int((y2 - zy2) * ppu),
            int((zx2 - x1) * ppu), int((y2 - zy1) * ppu))
    evalmod = __import__(T["evalmod"])
    results = {}
    for kind, blk_key, tag in (("正式拓扑", "formal_topology", "formal"),
                               ("候选拓扑（未确认语义）", "candidate_topology", "candidate")):
        blk3 = payload3[blk_key]
        entities = {
            "nodes": copy.deepcopy(blk3["nodes"]),
            "segments": copy.deepcopy(blk3["segments"]),
            "connectors": copy.deepcopy(blk3["connectors"]),
            "ports": copy.deepcopy(blk3["ports"]),
            "on_segment": copy.deepcopy(blk3["on_segment"]),
            "pending": [p for p in copy.deepcopy(blk3["pending"])
                        if p.get("kind") not in OLD_LEN_PENDING_KINDS],
            "ocr_classified": classified,
            "topology_kind": kind,
            "bind_stats": copy.deepcopy(blk3["bind_stats"]),
        }
        dil = config.LEN_CONN_EXCLUDE_DILATE_PX
        conn_rects = [(o["bbox_px"][0] - dil, o["bbox_px"][1] - dil,
                       o["bbox_px"][2] + 2 * dil, o["bbox_px"][3] + 2 * dil)
                      for o in payload3["objects"] if o.get("category") == "connector_outline"]
        pending_add, bstats = bind3.bind_lengths_scored(
            entities["segments"], classified, rects, ppu, exclude_rects=conn_rects)
        entities["pending"] += pending_add
        entities["bind_stats"]["length_candidate_bound"] = bstats["segs_candidate_bound"]
        entities["bind_stats"]["length_bind_stage4"] = {
            k: v for k, v in bstats.items() if k != "texts_rejected"}
        checks = check.check_entities(entities)
        m_old = evalmod.evaluate(entities, merged_ocr)
        fstats = blk3.get("anchor_filter_stats") if tag == "candidate" else None
        m_spec = eval5.evaluate_spec(entities, config.CODE_DIR / T["truth"], ppu,
                                     filter_stats=fstats)
        full_png = config.QA_DIR / ("%s_len_overlay7_%s_full_%s.png" % (T["prefix"], tag, ts))
        zoom_png = config.QA_DIR / ("%s_len_overlay7_%s_zoom_%s_%s.png" % (
            T["prefix"], tag, T["zoom_name"], ts))
        draw_length_overlay(gf, entities, bstats, full_png)
        draw_length_overlay(gf, entities, bstats, zoom_png, crop_px=crop)
        results[tag] = {"entities": entities, "checks": checks, "m_old": m_old,
                        "m_spec": m_spec, "bstats": bstats,
                        "overlay_full": full_png, "overlay_zoom": zoom_png}
        steps.append(step_record(
            "S6b-" + tag, True,
            "候选绑定=%d 冲突段=%d 低置信待确认段=%d 文字未绑=%d" % (
                bstats["segs_candidate_bound"], bstats["segs_conflict"],
                bstats["segs_lowconf_pending"], len(bstats["texts_rejected"]))))
        steps.append(step_record(
            "S7-" + tag, True,
            "spec: len_hit=%d/%d len_bound=%d nodeP=%.3f edgeTP=%d FP=%d overlay=%s" % (
                m_spec["length_hit"], m_spec["length_total"], m_spec["length_bound"],
                m_spec["node_precision"], m_spec["edge_tp"],
                m_spec["edge_fp_false_connections"], full_png.name),
            project_note="未冻结门槛，只报变化量，不判达标"))

    # ---------- 参数表 ----------
    payload = copy.deepcopy(payload3)
    payload["generated_at"] = datetime.now().isoformat()
    payload["round"] = 6
    payload["stage"] = 4
    payload["provenance"]["ocr"] = "S5b旋转OCR %s（基线复用阶段3 %s）" % (ocr_path.name, S3["ocr"])
    payload["provenance"]["config_change_vs_stage3"] = (
        "新增OCR_ROT_*/LEN_SCORE_*一组（旋转OCR+多特征打分）；"
        "上游（渲染/分区/对象/骨架/锚点/拓扑/编号绑定）复用阶段3产物未重跑；"
        "angle_deg改四点框长边重算（旧上边法对竖排字恒≈0）")
    payload["provenance"]["algorithm"] = (
        "阶段3 run_steps5 S1~S7+S4a产物 + run_stage4 S5b旋转OCR/S6b长度打分绑定/S7")
    payload["steps"] = steps
    payload["stage4_ocr"] = {"angles": angles, "segment_dir_hist": dir_hist,
                             "stats": {k: v for k, v in ocr_stats.items()
                                       if k not in ("dropped_same_text", "dropped_diff_text")},
                             "dropped_same_text_count": len(ocr_stats["dropped_same_text"]),
                             "dropped_diff_text": ocr_stats["dropped_diff_text"],
                             "ocr_file": str(ocr_path)}
    for tag, blk_key in (("formal", "formal_topology"), ("candidate", "candidate_topology")):
        r = results[tag]
        blk = payload[blk_key]
        blk["segments"] = r["entities"]["segments"]
        blk["pending"] = r["entities"]["pending"]
        blk["bind_stats"] = r["entities"]["bind_stats"]
        blk["checks"] = r["checks"]
        blk["metrics_old_caliber"] = r["m_old"]
        blk["metrics_spec_caliber"] = r["m_spec"]
        blk["length_bind_stats"] = {k: v for k, v in r["bstats"].items()}
        blk["length_overlay_full"] = str(r["overlay_full"])
        blk["length_overlay_zoom"] = str(r["overlay_zoom"])
    out_json = config.OUT_DIR / ("%s_params7_%s.json" % (T["prefix"], ts))
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_xlsx = config.OUT_DIR / ("%s_params7_%s.xlsx" % (T["prefix"], ts))
    write_excel5(results["formal"]["entities"], results["candidate"]["entities"],
                            results["formal"]["checks"], results["formal"]["m_spec"], out_xlsx)
    print("RESULT tile=%s params=%s" % (tile, out_json.name), flush=True)
    append_report(tile, T, ts, payload, payload3, results)
    return payload


def _len_lines(tag, m_old, m_spec, bstats):
    L = ["### %s长度结果" % tag, ""]
    L.append("- 认出率：旧口径 %.3f（%d/%d）；规范口径 %d/%d" % (
        m_old["length_label_accuracy"], m_old["length_hit"], m_old["length_total"],
        m_spec["length_hit"], m_spec["length_total"]))
    L.append("- 候选绑定段 %d；候选绑对 %d（可绑真值边 %d）；冲突段 %d；低置信待确认段 %d" % (
        bstats["segs_candidate_bound"], m_spec["length_bound"], m_spec["length_edges_total"],
        bstats["segs_conflict"], bstats["segs_lowconf_pending"]))
    L.append("- 文字未绑 %d 条（原因分布见参数表 length_bind_stats.texts_rejected）" % len(bstats["texts_rejected"]))
    L.append("- 长度未认出：%s" % ("、".join(m_spec["errors"]["length_labels_missed"]) or "无"))
    L.append("- 节点/边（应与阶段3一致）：节点P %.3f R %.3f；边TP %d FP %d" % (
        m_spec["node_precision"], m_spec["node_recall"], m_spec["edge_tp"],
        m_spec["edge_fp_false_connections"]))
    L.append("")
    return L


def append_report(tile, T, ts, payload, payload3, results):
    L = ["", "## 第六轮阶段4：长度绑定（GPT第五轮复审P1-3，旋转OCR+多特征打分，%s，运行时间戳 %s）" % (
        datetime.now().strftime("%Y-%m-%d %H:%M"), ts), ""]
    L.append("真值未改。上游复用阶段3产物（双拓扑/编号绑定/表矩形），只重跑旋转OCR与长度绑定；"
             "Q11未确认，长度确定值恒None，只出候选绑定（R42）。angle_deg改四点框长边重算"
             "（旧上边法对竖排字恒≈0，属旧病灶）。")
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
    o = payload["stage4_ocr"]
    L.append("### 旋转OCR")
    L.append("")
    L.append("- 旋转角 %s（段方向分箱+±90）；各角条目数 %s；合并后 %d 条。" % (
        o["angles"], o["stats"]["items_per_angle"], o["stats"]["merged_total"]))
    if o["stats"].get("dedupe_groups_multi", -1) >= 0:
        L.append("- 去重：多条同组 %d 组，同文本舍弃 %d 条，异文本舍弃 %d 条（清单见参数表 stage4_ocr.dropped_diff_text）。" % (
            o["stats"]["dedupe_groups_multi"], o["dropped_same_text_count"],
            len(o["dropped_diff_text"])))
    else:
        L.append("- OCR结果复用首次运行文件 %s（去重统计见首次运行参数表 stage4_ocr）。" % o["stats"].get("reused_ocr_file", ""))
    L.append("")
    for tag, name in (("formal", "正式拓扑"), ("candidate", "候选拓扑（未确认语义）")):
        r = results[tag]
        L += _len_lines(name, r["m_old"], r["m_spec"], r["bstats"])
    L.append("### 产物")
    L.append("")
    L.append("- 参数表：output/%s_params7_%s.json/.xlsx；OCR合并结果：qa/work_%s/ocr_7_%s.json" % (
        T["prefix"], ts, T["prefix"], ts))
    L.append("- 长度叠加图：正式 %s / %s；候选 %s / %s（绿框=候选绑定 红框=冲突 灰框=未绑 品红线=绑定线）" % (
        Path(results["formal"]["overlay_full"]).name, Path(results["formal"]["overlay_zoom"]).name,
        Path(results["candidate"]["overlay_full"]).name, Path(results["candidate"]["overlay_zoom"]).name))
    L.append("- 纯视觉审计：旋转OCR与绑定只吃PNG像素与阶段3段表，不读DXF。")
    target = config.ROOT / "docs" / ("试点报告_tileA.md" if tile == "tileA" else "验证报告_独立区.md")
    with open(target, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
