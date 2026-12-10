# -*- coding: utf-8 -*-
"""整图分块 + 逐块识别 + 提取与原图对比（2026-12-02用户指示）。

流程：以 layout 主排板区为范围切规则网格图片块（块400x300单位、
重叠60单位，参数在config TILE_*）→ 每块三图渲染（render3）→
逐块跑现有全链（layout局部→objects→走廊骨架→锚点→双拓扑→
OCR旋转复认→bind3，复用 run_steps5/run_stage4 同款模块与门控：
正式/候选双拓扑分开、长度只候选绑定，Q5~Q11未确认规则不变）→
每块对比图（原图+节点/段/长度绑定叠加）+ 对比统计 → 整图总览
拼贴对比图 + 全块汇总表 → 跨块重复候选只标注不合并（合并规则
待用户定）。

无真值的块不跑真值指标（不冒充验证）；块状态逐个记入 manifest，
跑了几块、剩几块如实报，不把部分说成全部。

用法：
  python3 run_tiling.py manifest
  python3 run_tiling.py render [--tiles T_r00_c00,...] [--limit N]
  python3 run_tiling.py recognize [--tiles ...] [--limit N]
  python3 run_tiling.py mosaic
  python3 run_tiling.py summary
  python3 run_tiling.py all [--limit N]   # manifest+render+recognize+mosaic+summary
产物：qa/tiles/manifest.json、qa/tiles/<id>/（三图+params.json+
stats.json+compare_overlay*.png）、qa/tiles/overview_compare.png、
qa/tiles/summary.csv/.json。
"""
import copy
import csv
import json
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# 路径引导（GPT 完整方案复审 P1-5：清除开发机绝对路径，Windows 可运行）：
# 本地依赖目录由环境变量 HARNESS_LOCAL_LIBS 指定，缺省为项目上级 .pylibs；
# 目录不存在时不硬插（Windows 干净环境按 requirements.txt pip 安装即可）。
_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import cv2
import numpy as np
from PIL import Image, ImageDraw

import bind as bind1
import bind2
import bind3
import check
import config
import layout as layout_mod
import objects as objects_mod
import ocr_rot
import ocr_tile
import render3
import trace4
import zone

TILES_DIR = config.QA_DIR / "tiles"
LAYOUT_PATH = config.QA_DIR / "work_overview" / "layout.json"
OVERVIEW_GEOM = config.QA_DIR / "work_overview" / "overview_geom_1px.png"
OLD_LEN_PENDING_KINDS = ("length_conflict", "ocr_low_conf_int")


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


# ---------------------------------------------------------------- 分块

def _axis_positions(start, end, size, overlap):
    """一维分块起点：步长=size-overlap，末块回退对齐（保证整块尺寸）。"""
    step = size - overlap
    if end - start <= size:
        return [start]
    pos = []
    x = start
    while x + size < end:
        pos.append(x)
        x += step
    last = end - size
    if not pos or abs(pos[-1] - last) > 1e-9:
        pos.append(last)
    return pos


def primary_formboard_bbox(layout):
    """layout 主排板区 bbox（evidence.primary=true，缺失则取最大排板区）。"""
    forms = [z for z in layout["zones"] if z["category"] == layout_mod.CAT_FORMBOARD]
    for z in forms:
        if z.get("evidence", {}).get("primary"):
            return [float(v) for v in z["bbox_drawing"]], z["zone_id"]
    z = max(forms, key=lambda z: z["area_units2"])
    return [float(v) for v in z["bbox_drawing"]], z["zone_id"]


def _intersect_area(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return ix * iy


def build_manifest(layout):
    """切网格 + 邻居 + 分区交叠 + 概览墨迹率，返回 manifest dict。"""
    fb, fb_id = primary_formboard_bbox(layout)
    fx1, fy1, fx2, fy2 = fb
    xs = _axis_positions(fx1, fx2, config.TILE_W_UNITS, config.TILE_OVERLAP_UNITS)
    # 行从上（y大）往下：行0贴排板区上界
    ys_top = _axis_positions(fy1, fy2, config.TILE_H_UNITS, config.TILE_OVERLAP_UNITS)
    ys = list(reversed(ys_top))  # 每项为块下界y1，行0最大
    ov = load_gray(OVERVIEW_GEOM)
    ob = [float(v) for v in layout["meta"]["overview_bbox_drawing"]]
    tiles = []
    for r, y1 in enumerate(ys):
        for c, x1 in enumerate(xs):
            tid = "T_r%02d_c%02d" % (r, c)
            bbox = [x1, y1, x1 + config.TILE_W_UNITS, y1 + config.TILE_H_UNITS]
            # 概览墨迹率（1px/单位，无字图）
            px1 = int(round(bbox[0] - ob[0])); px2 = int(round(bbox[2] - ob[0]))
            py1 = int(round(ob[3] - bbox[3])); py2 = int(round(ob[3] - bbox[1]))
            px1, py1 = max(px1, 0), max(py1, 0)
            px2, py2 = min(px2, ov.shape[1]), min(py2, ov.shape[0])
            sub = ov[py1:py2, px1:px2]
            ink = float((sub < 128).mean()) if sub.size else 0.0
            zones_ov = []
            tile_area = config.TILE_W_UNITS * config.TILE_H_UNITS
            nonform_area = 0.0
            for z in layout["zones"]:
                ia = _intersect_area(bbox, [float(v) for v in z["bbox_drawing"]])
                if ia <= 0:
                    continue
                zones_ov.append({"zone_id": z["zone_id"], "category": z["category"],
                                 "category_cn": z["category_cn"],
                                 "overlap_units2": round(ia, 1)})
                if z["category"] in (layout_mod.CAT_BIG_TABLE, layout_mod.CAT_TITLE,
                                     layout_mod.CAT_NOTES):
                    nonform_area += ia
            tiles.append({
                "tile_id": tid, "row": r, "col": c,
                "bbox_drawing": [round(v, 1) for v in bbox],
                "neighbors": {
                    "N": "T_r%02d_c%02d" % (r - 1, c) if r > 0 else None,
                    "S": "T_r%02d_c%02d" % (r + 1, c) if r < len(ys) - 1 else None,
                    "W": "T_r%02d_c%02d" % (r, c - 1) if c > 0 else None,
                    "E": "T_r%02d_c%02d" % (r, c + 1) if c < len(xs) - 1 else None,
                },
                "images": {"full": None, "geom": None, "rgb": None},
                "zones_overlap": zones_ov,
                "nonformboard_frac": round(min(nonform_area / tile_area, 1.0), 3),
                "ink_ratio_overview": round(ink, 5),
                "status": "pending",
                # 状态机（GPT R54 复审 P1-4）：分阶段状态分开记，
                # status 为汇总态 pending/rendered/recognized/
                # partial/failed/reviewed；stats 无值时写原因。
                "render_status": "pending",
                "recognition_status": "pending",
                "continuation_status": "pending",
                "review_status": "not_reviewed",
                "stats": None,
                "stats_missing_reason": "尚未渲染/识别",
            })
    return {
        "generated_at": datetime.now().isoformat(),
        "formboard_zone_id": fb_id,
        "formboard_bbox_drawing": fb,
        "tile_w_units": config.TILE_W_UNITS,
        "tile_h_units": config.TILE_H_UNITS,
        "overlap_units": config.TILE_OVERLAP_UNITS,
        "px_per_unit": config.PX_PER_UNIT,
        "n_rows": len(ys), "n_cols": len(xs), "n_tiles": len(tiles),
        "layout_source": str(LAYOUT_PATH),
        "tiles": tiles,
    }


def save_manifest(man):
    TILES_DIR.mkdir(parents=True, exist_ok=True)
    (TILES_DIR / "manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")


def load_manifest():
    return json.loads((TILES_DIR / "manifest.json").read_text(encoding="utf-8"))


def tile_by_id(man, tid):
    return next(t for t in man["tiles"] if t["tile_id"] == tid)


# ---------------------------------------------------------------- 渲染

def render_tiles(man, tile_ids):
    """逐块三图渲染（render3.render_dual），每块后落盘 manifest 可续跑。"""
    for tid in tile_ids:
        t = tile_by_id(man, tid)
        if t["status"] in ("rendered", "recognized"):
            print("skip rendered", tid, flush=True)
            continue
        t0 = time.time()
        work = TILES_DIR / tid
        full, geom, meta = render3.render_dual(
            tuple(t["bbox_drawing"]), work, tid, config.PX_PER_UNIT, "8px")
        t["images"] = {"full": str(full), "geom": str(geom),
                       "rgb": meta["output_rgb_png"]}
        t["render_meta"] = {"width_px": meta["width_px"], "height_px": meta["height_px"],
                            "entities_kept_full": meta["entities_kept_full"],
                            "elapsed_s": round(time.time() - t0, 1)}
        t["status"] = "rendered"
        t["render_status"] = "rendered"
        t["stats_missing_reason"] = "已渲染、尚未识别"
        save_manifest(man)
        print("rendered %s %.1fs" % (tid, time.time() - t0), flush=True)
    return man


# ---------------------------------------------------------------- 识别

def draw_compare_overlay(gf, entities, out_png):
    """对比图：原图底 + 段(橙) + 节点(蓝圈) + 长度框(绿候选绑定/
    红冲突/灰未绑) + 绑定线(品红)。与 run_stage4 叠加图同色口径，
    另加节点标记（本轮对比要求）。"""
    vis = cv2.cvtColor(gf, cv2.COLOR_GRAY2BGR)
    for s in entities["segments"]:
        pts = s.get("path_px") or []
        for i in range(len(pts) - 1):
            cv2.line(vis, (int(pts[i][0]), int(pts[i][1])),
                     (int(pts[i + 1][0]), int(pts[i + 1][1])), (0, 140, 255), 2)
    chosen = {}
    for s in entities["segments"]:
        for c in s.get("length_candidates") or []:
            if c.get("chosen_for_this_seg"):
                xs = [q[0] for q in c["text_box"]]
                ys = [q[1] for q in c["text_box"]]
                chosen[(round(sum(xs) / 4), round(sum(ys) / 4))] = (s, c)
    for it in entities.get("ocr_classified") or []:
        if it["category"] != "INT":
            continue
        box = np.array(it["box4"], dtype=np.int32)
        hit = chosen.get((round(it["cx"]), round(it["cy"])))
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
            _, _, _, _, near = bind3.point_to_path(
                it["cx"], it["cy"], hit[0]["path_px"])
            cv2.line(vis, (int(it["cx"]), int(it["cy"])),
                     (int(near[0]), int(near[1])), (255, 0, 255), 3)
            cv2.circle(vis, (int(near[0]), int(near[1])), 8, (255, 0, 255), -1)
    for n in entities["nodes"]:
        x, y = int(n["px"][0]), int(n["px"][1])
        cv2.circle(vis, (x, y), 12, (255, 0, 0), 3)
        lab = n.get("drawing_label") or n["machine_id"]
        cv2.putText(vis, lab, (x + 14, y - 8), cv2.FONT_HERSHEY_SIMPLEX,
                    0.8, (255, 0, 0), 2)
    cv2.imwrite(str(out_png), vis)
    return out_png


def recognize_tile(man, tid, layout):
    """单块全链（run_steps5 S2~S6 + run_stage4 S5b/S6b 同款，无真值评价）。"""
    t = tile_by_id(man, tid)
    bbox = tuple(t["bbox_drawing"])
    ppu = config.PX_PER_UNIT
    work = TILES_DIR / tid
    work.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    steps = []
    t0 = time.time()

    gf = load_gray(t["images"]["full"])
    gg = load_gray(t["images"]["geom"])
    steps.append(step_record("S1", gf.shape == gg.shape,
                             "复用分块渲染 %s shape=%s" % (tid, gf.shape)))

    # S2 layout 遮表
    rects, rect_ids = zone.tables_from_layout(layout, bbox, ppu, gg.shape)
    notes_rects, notes_ids = zone.notes_from_layout(
        layout, bbox, ppu, gg.shape)  # 技术要求区（GPT 第九轮 P1-02）
    mask = zone.make_mask(gg.shape, list(rects) + list(notes_rects))
    risks = zone.risks_from_layout(layout, bbox, ppu, gg.shape)
    steps.append(step_record("S2", True,
                             "rects=%d risk=%d（未确认只许候选门控不变）" % (len(rects), len(risks))))

    # S2b 对象隔离 + 走廊
    obj_list, corridor_mask, anchor_list, obj_stats = objects_mod.detect_objects(
        gg, mask, layout, bbox, ppu, scale=1.0)
    (work / "objects.json").write_text(json.dumps(
        {"tile": tid, "bbox_drawing": list(bbox), "px_per_unit": ppu,
         "objects": obj_list, "stats": obj_stats}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    oc = obj_stats["objects_by_category"]
    steps.append(step_record("S2b", obj_stats["corridor_px"] > 0,
                             "objects=%d 连接器%d 符号%d 端口候选%d 走廊px=%d" % (
                                 len(obj_list), oc.get("connector_outline", 0),
                                 oc.get("symbol_cluster", 0),
                                 oc.get("port_candidate", 0), obj_stats["corridor_px"])))

    # S3/S4 走廊追踪 + 双拓扑
    tr_raw = trace4.trace_corridor(gg, corridor_mask, scale=1.0)
    tr_formal, formal_stats = trace4.build_formal_topology(tr_raw)
    tr_cand, fstats = trace4.filter_by_anchors(tr_raw, anchor_list, gg.shape, scale=1.0)
    steps.append(step_record("S4", len(tr_formal["arcs"]) > 0,
                             "正式弧%d 候选弧%d(过滤前%d) anchors=%d" % (
                                 formal_stats["arcs_total"], fstats["arcs_kept"],
                                 fstats["arcs_before_filter"], len(anchor_list))))

    # S5 基线OCR + S6 编号绑定建实体
    base_ocr = ocr_tile.recognize_with_angle(gf)
    (work / "ocr_base.json").write_text(json.dumps(base_ocr, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    entities_f = bind2.build_entities2(tr_formal, base_ocr, ppu, bbox=bbox, table_rects=rects,
                                       topology_kind="正式拓扑",
                                       notes_rects=notes_rects)
    entities_c = bind2.build_entities2(tr_cand, base_ocr, ppu, bbox=bbox, table_rects=rects,
                                       topology_kind="候选拓扑（未确认语义）",
                                       notes_rects=notes_rects)
    steps.append(step_record("S5+S6", len(base_ocr) > 0,
                             "ocr=%d 正式nodes=%d/segs=%d 候选nodes=%d/segs=%d" % (
                                 len(base_ocr), len(entities_f["nodes"]),
                                 len(entities_f["segments"]), len(entities_c["nodes"]),
                                 len(entities_c["segments"]))))

    # S5b 旋转OCR + S6b 长度打分绑定（同 run_stage4）
    segs_all = entities_f["segments"] + entities_c["segments"]
    angles, dir_hist = ocr_rot.segment_rotation_angles(segs_all)
    merged_ocr, ocr_stats = ocr_rot.recognize_rotated(gf, angles, base_ocr)
    (work / "ocr_merged.json").write_text(json.dumps(merged_ocr, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    classified = []
    for it in merged_ocr:
        cat, norm = bind1.classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    steps.append(step_record("S5b", len(merged_ocr) > 0,
                             "angles=%s merged=%d" % (angles, len(merged_ocr))))

    dil = config.LEN_CONN_EXCLUDE_DILATE_PX
    conn_rects = [(o["bbox_px"][0] - dil, o["bbox_px"][1] - dil,
                   o["bbox_px"][2] + 2 * dil, o["bbox_px"][3] + 2 * dil)
                  for o in obj_list if o.get("category") == "connector_outline"]
    results = {}
    for tag, entities in (("formal", entities_f), ("candidate", entities_c)):
        entities["pending"] = [p for p in entities["pending"]
                               if p.get("kind") not in OLD_LEN_PENDING_KINDS]
        pending_add, bstats = bind3.bind_lengths_scored(
            entities["segments"], classified, rects, ppu, exclude_rects=conn_rects)
        entities["pending"] += pending_add
        entities["bind_stats"]["length_candidate_bound"] = bstats["segs_candidate_bound"]
        entities["bind_stats"]["length_bind_stage4"] = {
            k: v for k, v in bstats.items() if k != "texts_rejected"}
        entities["ocr_classified"] = classified
        checks = check.check_entities(entities)
        overlay = work / ("compare_overlay_%s.png" % tag)
        draw_compare_overlay(gf, entities, overlay)
        results[tag] = {"entities": entities, "checks": checks, "bstats": bstats,
                        "overlay": overlay}
        steps.append(step_record("S6b-" + tag, True,
                                 "候选绑定=%d 冲突段=%d 低置信段=%d 文字未绑=%d" % (
                                     bstats["segs_candidate_bound"], bstats["segs_conflict"],
                                     bstats["segs_lowconf_pending"],
                                     len(bstats["texts_rejected"]))))

    # 参数表（与 params7 同模型；无真值块不带真值指标，注明）
    # GPT 第十三轮任务 C：候选拓扑的 anchor_filter_stats（trace4 S4
    # 产出，run_steps5/run_stage4 同款字段名）随 params.json 持久化，
    # 验收时 run_acceptance 由此取回传给 eval5；旧 params.json 缺此
    # 字段时 .get() 得 None，eval5 判 not_assessed（见 eval5 docstring）。
    def blk(tag, gate_note):
        r = results[tag]
        e = r["entities"]
        return {
            "gate_note": gate_note,
            "bind_stats": e["bind_stats"],
            "nodes": e["nodes"], "segments": e["segments"],
            "connectors": e["connectors"], "ports": e["ports"],
            "on_segment": e["on_segment"], "pending": e["pending"],
            "checks": r["checks"],
            "length_bind_stats": {k: v for k, v in r["bstats"].items()},
            "compare_overlay": str(r["overlay"]),
        }

    payload = {
        "generated_at": datetime.now().isoformat(),
        "round": 6, "stage": "tiling", "tile": tid,
        "bbox_drawing": list(bbox), "px_per_unit": ppu,
        "provenance": {
            "render": "qa/tiles/%s/render_8px.json（render3三通道）" % tid,
            "layout": str(LAYOUT_PATH),
            "algorithm": "run_tiling 单块全链：S2 layout遮表+S2b对象走廊+S4双拓扑"
                         "+S5基线OCR+S6编号绑定+S5b旋转OCR+S6b长度打分绑定（同run_steps5/run_stage4）",
            "truth": "本块无冻结真值，不跑真值指标（不冒充验证）",
            "gate": "Q5~Q11未确认：正式拓扑仅程序产物，长度只候选绑定（R41/R42）",
        },
        "steps": steps,
        "tables_masked": rects,
        "risk_rects": [{"risk_id": r["risk_id"], "rect_px": r["bbox_px"],
                        "reason": r["reason"], "human_status": r["status"]} for r in risks],
        "objects": obj_list, "object_stats": obj_stats,
        "anchors": anchor_list,
        "stage4_ocr": {"angles": angles, "segment_dir_hist": dir_hist,
                       "merged_total": len(merged_ocr)},
        "formal_topology": blk("formal",
                               "正式拓扑（无锚点依赖）；Q5/Q6/Q7未确认+风险区未逐项确认，"
                               "仅作程序产物，未经人工工程确认不得作正式交付（R41/R44）。"),
        "candidate_topology": blk("candidate",
                                  "候选拓扑（未确认语义）：锚点吸附/切段仅作观察，"
                                  "不生成确定边，不覆盖正式拓扑（R41）。"),
    }
    # GPT 第十三轮任务 C：fstats 只与候选拓扑对应（正式拓扑无吸附/
    # 切段），只写进 candidate_topology，不进 formal_topology。
    payload["candidate_topology"]["anchor_filter_stats"] = fstats
    params_path = work / "params.json"
    params_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                           encoding="utf-8")

    def topo_stats(tag):
        r = results[tag]
        e = r["entities"]
        b = r["bstats"]
        return {
            "nodes": len(e["nodes"]), "segments": len(e["segments"]),
            "connectors": len(e["connectors"]), "ports": len(e["ports"]),
            "length_candidate_bound": b["segs_candidate_bound"],
            "length_conflict_segs": b["segs_conflict"],
            "length_lowconf_segs": b["segs_lowconf_pending"],
            "texts_rejected": len(b["texts_rejected"]),
            "pending_total": len(e["pending"]),
            "checks_pass": {k: v.get("pass") for k, v in r["checks"].items()
                            if isinstance(v, dict) and "pass" in v},
        }

    stats = {
        "tile_id": tid, "bbox_drawing": list(bbox),
        "elapsed_s": round(time.time() - t0, 1),
        "ink_ratio_overview": t["ink_ratio_overview"],
        "nonformboard_frac": t["nonformboard_frac"],
        "tables_masked": len(rects), "risk_rects": len(risks),
        "objects_by_category": oc,
        "corridor_px": obj_stats["corridor_px"],
        "anchors_total": len(anchor_list),
        "anchors_by_kind": {k: sum(1 for a in anchor_list if a["kind"] == k)
                            for k in ("N", "TERM", "IPS")},
        "ocr_base_items": len(base_ocr), "ocr_merged_items": len(merged_ocr),
        "formal": topo_stats("formal"), "candidate": topo_stats("candidate"),
        "params": str(params_path),
        "compare_overlay_formal": str(results["formal"]["overlay"]),
        "compare_overlay_candidate": str(results["candidate"]["overlay"]),
    }
    (work / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    t["stats"] = stats
    t.pop("stats_missing_reason", None)
    t["status"] = "recognized"
    t["recognition_status"] = "recognized"
    save_manifest(man)
    print("recognized %s %.1fs formal nodes=%d segs=%d bound=%d" % (
        tid, time.time() - t0, stats["formal"]["nodes"], stats["formal"]["segments"],
        stats["formal"]["length_candidate_bound"]), flush=True)
    return stats


def recognize_tiles(man, tile_ids, layout):
    for tid in tile_ids:
        t = tile_by_id(man, tid)
        if t["status"] == "recognized":
            print("skip recognized", tid, flush=True)
            continue
        if t["status"] != "rendered":
            print("skip not rendered", tid, t["status"], flush=True)
            continue
        try:
            recognize_tile(man, tid, layout)
        except Exception as e:
            import traceback
            traceback.print_exc()
            t["status"] = "failed"
            t["recognition_status"] = "failed"
            t["error"] = "%s: %s" % (type(e).__name__, e)
            t["stats_missing_reason"] = "识别失败：%s" % t["error"]
            save_manifest(man)
            print("FAILED %s %s" % (tid, e), flush=True)
    return man


# ---------------------------------------------------------------- 总览拼贴

def mosaic(man, kind="compare"):
    """整图总览拼贴：每块取对比图（已识别）/全图（已渲染）/白（未渲染），
    缩到1px/单位按块位置贴（重叠区后贴覆盖，图上画网格+块号）。"""
    fb = man["formboard_bbox_drawing"]
    W = int(round(fb[2] - fb[0]))
    H = int(round(fb[3] - fb[1]))
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    for t in man["tiles"]:
        src = None
        if kind == "compare" and t["status"] == "recognized" and t.get("stats"):
            src = t["stats"]["compare_overlay_formal"]
        elif t["images"].get("full"):
            src = t["images"]["full"]
        if not src or not Path(src).exists():
            continue
        img = Image.open(src).convert("RGB")
        tw = int(round(config.TILE_W_UNITS))
        th = int(round(config.TILE_H_UNITS))
        img = img.resize((tw, th))
        x = int(round(t["bbox_drawing"][0] - fb[0]))
        y = int(round(fb[3] - t["bbox_drawing"][3]))
        canvas.paste(img, (x, y))
    d = ImageDraw.Draw(canvas)
    for t in man["tiles"]:
        x = int(round(t["bbox_drawing"][0] - fb[0]))
        y = int(round(fb[3] - t["bbox_drawing"][3]))
        col = (0, 160, 0) if t["status"] == "recognized" else (
            (200, 160, 0) if t["status"] == "rendered" else (200, 0, 0))
        d.rectangle([x, y, x + config.TILE_W_UNITS, y + config.TILE_H_UNITS],
                    outline=col, width=2)
        d.text((x + 4, y + 3), "%s %s" % (t["tile_id"], t["status"]), fill=col)
    out = TILES_DIR / "overview_compare.png"
    canvas.save(str(out))
    print("mosaic ->", out, canvas.size, flush=True)
    return out


# ---------------------------------------------------------------- 汇总

def cross_tile_duplicates(man):
    """相邻已识别块在重叠区内的同坐标节点对（正式拓扑，容差
    TILE_DUP_TOL_UNITS）：只标注"跨块重复候选"，不合并。"""
    done = {t["tile_id"]: t for t in man["tiles"] if t["status"] == "recognized"}
    nodes = {}
    for tid, t in done.items():
        p = json.loads((TILES_DIR / tid / "params.json").read_text(encoding="utf-8"))
        nodes[tid] = p["formal_topology"]["nodes"]
    pairs = []
    seen = set()
    for tid, t in done.items():
        for nb in (t["neighbors"]["E"], t["neighbors"]["S"]):
            if not nb or nb not in done or (tid, nb) in seen:
                continue
            seen.add((tid, nb))
            for a in nodes[tid]:
                for b in nodes[nb]:
                    dx = a["drawing_xy"][0] - b["drawing_xy"][0]
                    dy = a["drawing_xy"][1] - b["drawing_xy"][1]
                    dist = math.hypot(dx, dy)
                    if dist <= config.TILE_DUP_TOL_UNITS:
                        pairs.append({
                            "tile_a": tid, "node_a": a["machine_id"],
                            "label_a": a.get("drawing_label") or "",
                            "tile_b": nb, "node_b": b["machine_id"],
                            "label_b": b.get("drawing_label") or "",
                            "dist_units": round(dist, 1),
                            "drawing_xy": a["drawing_xy"],
                            "note": "跨块重复候选（只标注不合并，合并规则待用户定）",
                        })
    return pairs


def summarize(man):
    rows = []
    for t in man["tiles"]:
        s = t.get("stats") or {}
        f = s.get("formal") or {}
        rows.append({
            "tile_id": t["tile_id"], "row": t["row"], "col": t["col"],
            "bbox": ",".join(str(v) for v in t["bbox_drawing"]),
            "status": t["status"],
            "ink_ratio": t["ink_ratio_overview"],
            "nonformboard_frac": t["nonformboard_frac"],
            "anchors": s.get("anchors_total", ""),
            "formal_nodes": f.get("nodes", ""), "formal_segs": f.get("segments", ""),
            "formal_len_bound": f.get("length_candidate_bound", ""),
            "formal_len_conflict": f.get("length_conflict_segs", ""),
            "formal_pending": f.get("pending_total", ""),
            "elapsed_s": s.get("elapsed_s", ""),
        })
    csv_path = TILES_DIR / "summary.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    dups = cross_tile_duplicates(man)
    summary = {
        "generated_at": datetime.now().isoformat(),
        "n_tiles": man["n_tiles"],
        "status_counts": {st: sum(1 for t in man["tiles"] if t["status"] == st)
                          for st in sorted({t["status"] for t in man["tiles"]})},
        "recognized_tiles": [t["tile_id"] for t in man["tiles"]
                             if t["status"] == "recognized"],
        "not_recognized_tiles": [t["tile_id"] for t in man["tiles"]
                                 if t["status"] != "recognized"],
        "totals_formal": {
            k: sum((t.get("stats") or {}).get("formal", {}).get(k, 0)
                   for t in man["tiles"] if t["status"] == "recognized")
            for k in ("nodes", "segments", "length_candidate_bound",
                      "length_conflict_segs", "pending_total")},
        "cross_tile_duplicate_candidates": dups,
        "cross_tile_duplicate_count": len(dups),
        "note": "跨块重复只标注不合并；未识别块在not_recognized_tiles如实列，不冒充全图完成",
    }
    (TILES_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print("summary ->", csv_path, summary["status_counts"],
          "dup_candidates=", len(dups), flush=True)
    return summary


# ---------------------------------------------------------------- 入口

def _select(man, argv, default_statuses):
    if "--tiles" in argv:
        ids = argv[argv.index("--tiles") + 1].split(",")
        return [i.strip() for i in ids if i.strip()]
    ids = [t["tile_id"] for t in man["tiles"] if t["status"] in default_statuses]
    if "--limit" in argv:
        ids = ids[:int(argv[argv.index("--limit") + 1])]
    return ids


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "manifest"
    argv = sys.argv[2:]
    layout = zone.load_layout(LAYOUT_PATH)
    if cmd == "manifest" or not (TILES_DIR / "manifest.json").exists():
        man = build_manifest(layout)
        save_manifest(man)
        print("manifest: %d tiles (%dx%d) formboard=%s" % (
            man["n_tiles"], man["n_rows"], man["n_cols"],
            man["formboard_bbox_drawing"]), flush=True)
        if cmd == "manifest":
            return
    else:
        man = load_manifest()
    if cmd in ("render", "all"):
        render_tiles(man, _select(man, argv, ("pending",)))
    if cmd in ("recognize", "all"):
        recognize_tiles(man, _select(man, argv, ("rendered",)), layout)
    if cmd in ("mosaic", "all"):
        mosaic(man)
    if cmd in ("summary", "all"):
        summarize(man)


if __name__ == "__main__":
    main()
