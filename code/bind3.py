# -*- coding: utf-8 -*-
"""长度多特征打分绑定（第六轮阶段4，GPT第五轮复审P1-3）。

旧绑定（bind2）只有距离带+夹角门，一段多字即冲突拒识，且同一文字
可同时落进多段候选。本模块改多特征打分（需求R42字段齐）：
- 子分[0,1]：到段距离 / 字向与段向夹角 / 投影位置（中点附近加分）/
  相对侧（文字在段侧旁而非压线）；权重在config.py。
- 先逐文字对候选段打分：最佳须>=LEN_SCORE_MIN且与次佳差>=
  LEN_COMPETE_MARGIN，否则该文字不绑（记低分/竞争冲突原因）。
- 再逐段收：一段收多个文字记冲突待确认；恰一个且非低置信才
  候选绑定。Q11未确认：length确定值恒None，值只进
  length_candidate_value，状态上限候选绑定（R42）。
几何只用段path_px（阶段3产物，采样点列）与OCR框（像素证据）。
"""
import math

import numpy as np

import bind as bind1
import config


def _in_rects(cx, cy, rects):
    if not rects:
        return False
    return any(x <= cx <= x + w and y <= cy <= y + h for (x, y, w, h) in rects)


def _norm180(ang):
    while ang > 90:
        ang -= 180
    while ang <= -90:
        ang += 180
    return ang


def point_to_path(cx, cy, path_px):
    """点到段点列的最短距离与投影信息。

    返回 (dist_px, t_frac, local_dir_deg, signed_perp_px)：
    t_frac为最近点沿点列弧长分数[0,1]；local_dir为最近点邻域走向；
    signed_perp为带符号垂距（段向左侧为正）。
    """
    pts = np.array(path_px, dtype=np.float64)
    d2 = (pts[:, 0] - cx) ** 2 + (pts[:, 1] - cy) ** 2
    i = int(np.argmin(d2))
    dist = float(math.sqrt(d2[i]))
    seg = np.diff(pts, axis=0)
    seglen = np.hypot(seg[:, 0], seg[:, 1])
    total = float(seglen.sum())
    t = float(seglen[:i].sum() / total) if total > 0 else 0.5
    i1, i2 = max(0, i - 4), min(len(pts) - 1, i + 4)
    v = pts[i2] - pts[i1]
    if v[0] == 0 and v[1] == 0:
        v = pts[-1] - pts[0]
    local_dir = _norm180(math.degrees(math.atan2(v[1], v[0])))
    # 带符号垂距：段向单位向量 x (文字-最近点) 的z分量
    u = v / (np.hypot(*v) or 1.0)
    w = np.array([cx, cy]) - pts[i]
    signed = float(u[0] * w[1] - u[1] * w[0])
    return dist, round(t, 3), round(local_dir, 1), round(signed, 1), [float(pts[i][0]), float(pts[i][1])]


def score_pair(item, dist, t, local_dir, signed, band):
    """多特征打分。返回 (total, breakdown dict)。"""
    dist_s = max(0.0, 1.0 - dist / band)
    if item.get("box_aspect", 1.0) >= config.LEN_TEXT_DIR_ASPECT_MIN:
        ad = bind1.angle_diff(item["angle_deg"], local_dir)
        ang_s = max(0.0, 1.0 - ad / config.LENGTH_ANGLE_MAX_DEG)
        ang_reliable = True
    else:
        ad, ang_s, ang_reliable = None, 0.5, False
    proj_s = max(0.0, 1.0 - abs(t - 0.5) * 2.0)
    side_s = 0.5 + 0.5 * min(1.0, abs(signed) / config.LEN_SIDE_FULL_PX)
    total = (config.LEN_SCORE_W_DIST * dist_s + config.LEN_SCORE_W_ANG * ang_s
             + config.LEN_SCORE_W_PROJ * proj_s + config.LEN_SCORE_W_SIDE * side_s)
    return round(total, 4), {
        "dist_score": round(dist_s, 3), "angle_diff_deg": (round(ad, 1) if ad is not None else None),
        "angle_score": round(ang_s, 3), "angle_reliable": ang_reliable,
        "proj_t": t, "proj_score": round(proj_s, 3),
        "signed_perp_px": signed, "side_score": round(side_s, 3),
    }


def bind_lengths_scored(segments, classified, table_rects, px_per_unit,
                        exclude_rects=None):
    """对段表重做长度绑定（原地改段长度字段）。返回 (pending_add, stats)。

    segments：阶段3段表（dict列表，含path_px/end_nodes/seg_id）。
    classified：OCR分类条目（category/normalized/low_conf/box4等）。
    exclude_rects：连接器外形框[x,y,w,h]，框内INT不作长度候选（孔位号排除）。
    只处理两端齐（n_end_nodes==2）的段；其余段长度字段置未识别。
    夹角只作打分特征不作硬门：斜段旁的水平标注（如tileA IP83旁"170"，
    字向0°段向约50°）硬门会整条丢弃，改由总分与竞争差兜底。
    """
    scale = px_per_unit / 8.0
    band = config.LENGTH_BAND_PX * scale
    int_all = [it for it in classified if it["category"] == "INT"
               and not _in_rects(it["cx"], it["cy"], table_rects)]
    int_items = [it for it in int_all
                 if not _in_rects(it["cx"], it["cy"], exclude_rects)]
    n_excluded_conn = len(int_all) - len(int_items)
    pending_add = []
    for it in classified:
        if it["category"] == "INT" and it["low_conf"]:
            pending_add.append({"kind": "ocr_low_conf_int", "text": it["normalized"],
                                "confidence": it["confidence"]})
    bindable = [s for s in segments if s.get("n_end_nodes") == 2 and len(s.get("path_px") or []) >= 2]
    # ---- 逐文字打分选段 ----
    text_choice = {}   # id(item) -> (seg, score, breakdown, dist, near_pt)
    text_reject = []   # 未绑文字及原因
    seg_cands = {s["seg_id"]: [] for s in bindable}  # seg_id -> [(item,score,bd,dist,near)]
    for it in int_items:
        scored = []
        for s in bindable:
            dist, t, ldir, signed, near = point_to_path(it["cx"], it["cy"], s["path_px"])
            if dist > band:
                continue
            total, bd = score_pair(it, dist, t, ldir, signed, band)
            scored.append((total, s, bd, dist, near))
        if not scored:
            text_reject.append({"text": it["normalized"], "reason": "no_candidate_seg",
                                "cx": it["cx"], "cy": it["cy"]})
            continue
        scored.sort(key=lambda r: -r[0])
        best = scored[0]
        second = scored[1] if len(scored) > 1 else None
        # 全部候选先记入各段候选表（R42竞争情况字段用）
        for total, s, bd, dist, near in scored:
            seg_cands[s["seg_id"]].append((it, total, bd, dist, near, scored))
        if best[0] < config.LEN_SCORE_MIN:
            text_reject.append({"text": it["normalized"], "reason": "low_score",
                                "best_seg": best[1]["seg_id"], "best_score": best[0],
                                "cx": it["cx"], "cy": it["cy"]})
            continue
        if second is not None and best[0] - second[0] < config.LEN_COMPETE_MARGIN:
            text_reject.append({"text": it["normalized"], "reason": "ambiguous_competition",
                                "best_seg": best[1]["seg_id"], "best_score": best[0],
                                "second_seg": second[1]["seg_id"], "second_score": second[0],
                                "cx": it["cx"], "cy": it["cy"]})
            continue
        text_choice[id(it)] = (best[1], best[0], best[2], best[3], best[4])
    # ---- 逐段收文字 ----
    seg_texts = {}
    for it in int_items:
        ch = text_choice.get(id(it))
        if ch:
            seg_texts.setdefault(ch[0]["seg_id"], []).append(it)
    n_bound = n_conflict = n_lowconf = 0
    for s in segments:
        seg_id = s["seg_id"]
        # 候选记录（R42：文字框/原文/置信/候选边/距离/方向评分/竞争情况）
        cand_recs = []
        for (it, total, bd, dist, near, scored) in seg_cands.get(seg_id, []):
            cand_recs.append({
                "text_box": it["box4"], "raw_text": it["text"],
                "normalized": it["normalized"], "confidence": it["confidence"],
                "ocr_status": "低置信待确认" if it["low_conf"] else "认出",
                "source_rot_deg": it.get("source_rot_deg", 0.0),
                "candidate_seg_id": seg_id, "dist_px": round(dist, 1),
                "direction_score_deg": bd["angle_diff_deg"],
                "score": total, "score_breakdown": bd,
                "competing_seg_ids": [r[1]["seg_id"] for r in scored if r[1]["seg_id"] != seg_id],
                "competing_scores": [r[0] for r in scored if r[1]["seg_id"] != seg_id],
                "chosen_for_this_seg": text_choice.get(id(it), (None,))[0] is s,
            })
        chosen = seg_texts.get(seg_id, [])
        # R42：确定值恒None；候选值单独存；状态上限候选绑定
        s["length"] = None
        s["length_candidates"] = cand_recs
        if len(chosen) == 1 and not chosen[0]["low_conf"]:
            it = chosen[0]
            s["length_candidate_value"] = int(it["normalized"])
            s["length_label_text"] = it["text"]
            s["length_source"] = "标注"
            s["length_status"] = "候选绑定"
            s["length_ocr_status"] = "认出"
            n_bound += 1
        elif len(chosen) == 1:
            s["length_candidate_value"] = None
            s["length_label_text"] = chosen[0]["text"]
            s["length_source"] = "未识别"
            s["length_status"] = "待确认"
            s["length_ocr_status"] = "低置信待确认"
            n_lowconf += 1
        elif len(chosen) > 1:
            s["length_candidate_value"] = None
            s["length_label_text"] = None
            s["length_source"] = "未识别"
            s["length_status"] = "待确认"
            s["length_ocr_status"] = "认出" if any(not c["low_conf"] for c in chosen) else "低置信待确认"
            pending_add.append({"kind": "length_conflict", "seg_id": seg_id,
                                "values": [c["normalized"] for c in chosen]})
            n_conflict += 1
        else:
            s["length_candidate_value"] = None
            s["length_label_text"] = None
            s["length_source"] = "未识别"
            s["length_status"] = "未识别" if not cand_recs else "待确认"
            s["length_ocr_status"] = "认出" if cand_recs else "未认出"
        s["length_ocr"] = (
            {"text": s["length_label_text"],
             "dist_px": cand_recs[0]["dist_px"],
             "angle_diff_deg": cand_recs[0]["direction_score_deg"],
             "confidence": cand_recs[0]["confidence"],
             "score": cand_recs[0]["score"]}
            if len(cand_recs) == 1 else
            ({"conflict": [c["normalized"] for c in cand_recs]} if cand_recs else None))
    stats = {"int_items_outside_tables": len(int_items),
             "int_excluded_in_connector_bbox": n_excluded_conn,
             "texts_chosen": len(text_choice),
             "texts_rejected": text_reject,
             "segs_candidate_bound": n_bound,
             "segs_conflict": n_conflict,
             "segs_lowconf_pending": n_lowconf}
    return pending_add, stats
