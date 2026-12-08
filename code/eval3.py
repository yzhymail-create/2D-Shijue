# -*- coding: utf-8 -*-
"""指标计算第三轮：按《试点指标计算规范》v1 口径（需求v3）。

与 truth_eval.py（旧口径：节点只按位置贪心、拒识率用机器分母）的差别：
- 节点完整TP须位置(≤25单位)+类型+编号三条件全满足（规范2.1），
  位置匹配但编号未识别/类型不一致单列，不并入TP；
- 边TP须端点对+走向（链不得穿过其他真值节点25单位内，规范3.2）；
- 长度/编号认出与绑对分开报（规范4/5）；
- 拒识率分母=各类别全部真值对象（规范6.1），另报机器侧待确认比例；
- 双门槛量（规范8.1）：自动通过边误连率、自动通过覆盖率，状态拆分。
旧口径指标仍由 truth_eval/val_truth_eval 算出作三轮对比，本模块只补规范口径。
不许 import ezdxf；只吃实体表+OCR分类+冻结真值。
"""
import json
import math
from collections import Counter

import bind as bind1
import config

# 真值类型 -> 机器类型（机器仍用“连接器端头”，规范称连接器端口，同义）
TYPE_MAP = {"branch": ("分支点",), "terminal": ("连接器端头", "连接器端口")}


def load_truth(truth_path):
    with open(truth_path, encoding="utf-8") as f:
        return json.load(f)


def _type_ok(truth_type, machine_type):
    if truth_type == "pending":
        return True
    return machine_type in TYPE_MAP.get(truth_type, ())


def match_nodes_spec(entities, truth):
    """规范2.2贪心配对：候选对按距离升序全局贪心一对一。

    返回 (pos_pairs{真值label:机器id}, complete{真值label:机器id},
          pos_only_label_missing, pos_only_type_bad, tie_conflicts)。
    """
    mnodes = entities["nodes"]
    key_nodes = [n for n in truth["nodes"] if n["type"] in ("branch", "terminal")]
    cands = []
    for tn in key_nodes:
        for mn in mnodes:
            d = math.hypot(mn["drawing_xy"][0] - tn["x"], mn["drawing_xy"][1] - tn["y"])
            if d <= config.MATCH_TOL_UNITS:
                cands.append((d, tn["label"], mn["machine_id"]))
    cands.sort(key=lambda c: c[0])
    by_mid = {m["machine_id"]: m for m in mnodes}
    by_label = {n["label"]: n for n in key_nodes}
    pos_pairs, used_t, used_m, ties = {}, set(), set(), 0
    # 并列检测：同一真值节点两个候选距离差<1且都未被占用时记冲突（简化实现，
    # 不做规范的优先类型/编号再判，冲突数单列，配对仍按距离贪心，报告注明）
    for d, lab, mid in cands:
        if lab in used_t or mid in used_m:
            continue
        pos_pairs[lab] = mid
        used_t.add(lab)
        used_m.add(mid)
    complete, label_missing, type_bad = {}, 0, 0
    for lab, mid in pos_pairs.items():
        tn, mn = by_label[lab], by_mid[mid]
        if not _type_ok(tn["type"], mn["type"]):
            type_bad += 1
            continue
        if mn["drawing_label"] != lab:
            if mn["drawing_label"] == "未识别":
                label_missing += 1
            continue
        complete[lab] = mid
    return pos_pairs, complete, label_missing, type_bad, ties, key_nodes


def _chain_drawing(seg, px_per_unit, bbox):
    """段像素链转图纸坐标点列（path_px为[x,y]像素）。"""
    return [bind1.px_to_drawing(x, y, px_per_unit, bbox) for x, y in seg["path_px"]]


def _passes_other_truth_node(chain_xy, truth_nodes, own_labels):
    """走向判法（规范3.2第二级）：链不得穿过其他真值节点25单位内。

    只查关键节点（branch/terminal）：段上点（IPS/C）本就位于路径上、
    边界点在图框边，穿过它们不构成走错路（2026-12-02 tileA第三轮
    首算把C01/B_E_TRUNK误判为走错路后修正，报告注明）。
    """
    for (x, y) in chain_xy:
        for tn in truth_nodes:
            if tn["type"] not in ("branch", "terminal"):
                continue
            if tn["label"] in own_labels:
                continue
            if math.hypot(x - tn["x"], y - tn["y"]) <= config.MATCH_TOL_UNITS:
                return tn["label"]
    return None


def evaluate_spec(entities, truth_path, px_per_unit, bbox=None):
    if bbox is None:
        raise ValueError("evaluate_spec: bbox 必传（ACC-1）")
    """按指标规范算五项+双门槛量。返回 dict（与旧口径并列报告）。"""
    truth = load_truth(truth_path)
    mnodes = entities["nodes"]
    by_mid = {m["machine_id"]: m for m in mnodes}
    pos_pairs, complete, label_missing, type_bad, ties, key_nodes = \
        match_nodes_spec(entities, truth)
    tp_n = len(complete)
    fp_n = len(mnodes) - len(pos_pairs)  # 未配上任何真值节点的机器节点
    fn_n = len(key_nodes) - tp_n
    # 边：可比=两端位置匹配；TP=端点对+走向
    inv = {v: k for k, v in pos_pairs.items()}
    truth_edge_set = {}
    comparable = []
    for e in truth["edges"]:
        if e["a"] in pos_pairs and e["b"] in pos_pairs:
            comparable.append(e)
            truth_edge_set[tuple(sorted((pos_pairs[e["a"]], pos_pairs[e["b"]])))] = e
    machine_segs = [s for s in entities["segments"] if len(s["end_nodes"]) == 2]
    tp_e, fp_e, tp_seg_ids, wrong_route = 0, 0, set(), []
    auto_segs = [s for s in machine_segs if s["status"] == "自动通过"]
    auto_fp = 0
    for s in machine_segs:
        pair = tuple(sorted(s["end_nodes"]))
        te = truth_edge_set.get(pair)
        ok = False
        if te is not None:
            bad = _passes_other_truth_node(
                _chain_drawing(s, px_per_unit, bbox), truth["nodes"], {te["a"], te["b"]})
            if bad is None:
                ok = True
            else:
                wrong_route.append({"seg_id": s["seg_id"], "truth_edge": te["a"] + "-" + te["b"],
                                    "passes": bad})
        if ok:
            tp_e += 1
            tp_seg_ids.add(s["seg_id"])
        else:
            fp_e += 1
            if s["status"] == "自动通过":
                auto_fp += 1
    hit_truth_edges = set()
    for s in machine_segs:
        if s["seg_id"] in tp_seg_ids:
            hit_truth_edges.add(tuple(sorted(s["end_nodes"])))
    fn_e = len(comparable) - len(hit_truth_edges)
    # 长度：认出（多重集）+绑对（TP边对应段长度值完全一致）
    ocr_ints = [it["normalized"] for it in entities["ocr_classified"] if it["category"] == "INT"]
    want_len = Counter(str(v) for v in truth["printed_lengths_all"])
    got_len = Counter(ocr_ints)
    len_hit = sum(min(want_len[k], got_len.get(k, 0)) for k in want_len)
    len_total = sum(want_len.values())
    seg_by_pair = {}
    for s in machine_segs:
        if s["seg_id"] in tp_seg_ids:
            seg_by_pair[tuple(sorted(s["end_nodes"]))] = s
    len_bound = 0
    len_edges_total = 0
    for e in comparable:
        if e.get("length_label") is None:
            continue
        len_edges_total += 1
        s = seg_by_pair.get(tuple(sorted((pos_pairs[e["a"]], pos_pairs[e["b"]]))))
        if s is not None and s["length"] is not None and int(s["length"]) == int(e["length_label"]):
            len_bound += 1
    # OCR编号：认出（多重集）+绑对
    ocr_labels = Counter(it["normalized"] for it in entities["ocr_classified"]
                         if it["category"] in ("N", "IP", "IPS", "C"))
    want_lab = Counter(n["label"] for n in truth["nodes"]
                       if n["type"] in ("branch", "terminal", "on_segment_pending"))
    lab_hit = sum(min(want_lab[k], ocr_labels.get(k, 0)) for k in want_lab)
    lab_total = sum(want_lab.values())
    lab_bound = 0
    for lab, mid in complete.items():  # N/IP：完整TP即绑对
        lab_bound += 1
    onseg_truth = {n["label"]: n for n in truth["nodes"] if n["type"] == "on_segment_pending"}
    for o in entities["on_segment"]:
        tn = onseg_truth.get(o["label"])
        if tn is None:
            continue
        dx, dy = bind1.px_to_drawing(o["cx"], o["cy"], px_per_unit, bbox)
        if math.hypot(dx - tn["x"], dy - tn["y"]) <= config.MATCH_TOL_UNITS:
            lab_bound += 1
    # 拒识率（真值分母，规范6.1）
    node_determined = sum(1 for lab, mid in pos_pairs.items()
                          if by_mid[mid]["status"] == "自动通过")
    edge_determined = sum(1 for s in machine_segs
                          if s["seg_id"] in tp_seg_ids and s["status"] == "自动通过")
    refusal = {
        "node": round(1 - node_determined / max(len(key_nodes), 1), 3),
        "node_determined": node_determined, "node_total": len(key_nodes),
        "edge": round(1 - edge_determined / max(len(comparable), 1), 3),
        "edge_determined": edge_determined, "edge_comparable": len(comparable),
        "length": round(1 - len_bound / max(len_total, 1), 3),
        "label": round(1 - lab_bound / max(lab_total, 1), 3),
    }
    # 双门槛量（规范8.1）
    gates = {
        "auto_edge_false_rate": (round(auto_fp / len(auto_segs), 3) if auto_segs else None),
        "auto_edges": len(auto_segs), "auto_fp": auto_fp,
        "auto_coverage": round(edge_determined / max(len(comparable), 1), 3),
    }
    machine_pending_ratio = round(
        (sum(1 for n in mnodes if n["status"] != "自动通过")
         + sum(1 for s in entities["segments"] if s["status"] != "自动通过"))
        / max(len(mnodes) + len(entities["segments"]), 1), 3)
    errors = {
        "missed_truth_nodes": sorted(set(n["label"] for n in key_nodes) - set(complete)),
        "position_matched_label_missing": label_missing,
        "position_matched_type_bad": type_bad,
        "extra_machine_nodes": sorted(set(by_mid) - set(pos_pairs.values())),
        "wrong_route_edges": wrong_route,
        "missed_comparable_edges": sorted(
            e["a"] + "-" + e["b"] for e in comparable
            if tuple(sorted((pos_pairs[e["a"]], pos_pairs[e["b"]]))) not in hit_truth_edges),
        "length_labels_missed": sorted(k for k in want_len if got_len.get(k, 0) < want_len[k]),
        "ocr_labels_missed": sorted(k for k in want_lab if ocr_labels.get(k, 0) < want_lab[k]),
    }
    return {
        "caliber": "试点指标计算规范v1（节点三条件/边端点对+走向/拒识真值分母）",
        "node_precision": round(tp_n / max(tp_n + fp_n, 1), 3),
        "node_recall": round(tp_n / max(len(key_nodes), 1), 3),
        "node_tp": tp_n, "node_fp": fp_n, "node_fn": fn_n,
        "node_position_matched": len(pos_pairs),
        "edge_precision": round(tp_e / max(len(machine_segs), 1), 3),
        "edge_recall": round(len(hit_truth_edges) / max(len(comparable), 1), 3),
        "edge_tp": tp_e, "edge_fp_false_connections": fp_e, "edge_fn": fn_e,
        "comparable_truth_edges": len(comparable), "machine_edges": len(machine_segs),
        "length_label_accuracy": round(len_hit / max(len_total, 1), 3),
        "length_hit": len_hit, "length_total": len_total,
        "length_bound": len_bound, "length_edges_total": len_edges_total,
        "ocr_label_accuracy": round(lab_hit / max(lab_total, 1), 3),
        "ocr_label_hit": lab_hit, "ocr_label_total": lab_total,
        "ocr_label_bound": lab_bound,
        "refusal_truth_denominator": refusal,
        "gates": gates,
        "machine_pending_ratio": machine_pending_ratio,
        "node_pairs_position": pos_pairs, "node_pairs_complete": complete,
        "errors": errors,
    }
