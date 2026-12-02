# -*- coding: utf-8 -*-
"""独立验证区真值对比：与truth_eval.py同口径，仅真值文件换为truth_val.json（R32）。"""
import json
import math
from collections import Counter

import config


def load_truth():
    with open(config.CODE_DIR / "truth_val.json", encoding="utf-8") as f:
        return json.load(f)


def evaluate(entities, ocr_items):
    truth = load_truth()
    mnodes = entities["nodes"]
    truth_key_nodes = [n for n in truth["nodes"] if n["type"] in ("branch", "terminal")]
    matched_t, matched_m, node_pairs = set(), set(), {}
    for tn in truth_key_nodes:
        best, bd = None, 1e18
        for mn in mnodes:
            if mn["machine_id"] in matched_m:
                continue
            d = math.hypot(mn["drawing_xy"][0] - tn["x"], mn["drawing_xy"][1] - tn["y"])
            if d < bd:
                bd, best = d, mn
        if best is not None and bd <= config.MATCH_TOL_UNITS:
            matched_t.add(tn["label"])
            matched_m.add(best["machine_id"])
            node_pairs[tn["label"]] = best["machine_id"]
    tp_n = len(matched_t)
    fp_n = len(mnodes) - len(matched_m)
    fn_n = len(truth_key_nodes) - tp_n
    node_prec = tp_n / max(tp_n + fp_n, 1)
    node_rec = tp_n / max(tp_n + fn_n, 1)
    truth_pairs = set()
    comparable_truth_edges = 0
    for e in truth["edges"]:
        if e["a"] in node_pairs and e["b"] in node_pairs:
            truth_pairs.add(tuple(sorted((node_pairs[e["a"]], node_pairs[e["b"]]))))
            comparable_truth_edges += 1
    machine_pairs = []
    for s in entities["segments"]:
        if len(s["end_nodes"]) == 2:
            machine_pairs.append(tuple(sorted(s["end_nodes"])))
    tp_e = sum(1 for p in machine_pairs if p in truth_pairs)
    fp_e = len(machine_pairs) - tp_e
    fn_e = comparable_truth_edges - len(set(machine_pairs) & truth_pairs)
    edge_prec = tp_e / max(len(machine_pairs), 1)
    edge_rec = (len(set(machine_pairs) & truth_pairs) / max(comparable_truth_edges, 1))
    ocr_ints = [it["normalized"] for it in entities["ocr_classified"] if it["category"] == "INT"]
    want = Counter(str(v) for v in truth["printed_lengths_all"])
    got = Counter(ocr_ints)
    len_hit = sum(min(want[k], got.get(k, 0)) for k in want)
    len_acc = len_hit / max(sum(want.values()), 1)
    ocr_labels = Counter(it["normalized"] for it in entities["ocr_classified"]
                         if it["category"] in ("N", "IP", "IPS", "C"))
    want_lab = Counter(n["label"] for n in truth["nodes"]
                       if n["type"] in ("branch", "terminal", "on_segment_pending"))
    lab_hit = sum(min(want_lab[k], ocr_labels.get(k, 0)) for k in want_lab)
    ocr_acc = lab_hit / max(sum(want_lab.values()), 1)
    total_recs = len(mnodes) + len(entities["segments"])
    refused = (sum(1 for n in mnodes if n["status"] != "自动通过")
               + sum(1 for s in entities["segments"] if s["status"] != "自动通过"))
    refusal_rate = refused / max(total_recs, 1)
    errors = {
        "missed_truth_nodes": sorted(set(n["label"] for n in truth_key_nodes) - matched_t),
        "extra_machine_nodes": sorted(set(m["machine_id"] for m in mnodes) - matched_m),
        "false_edges": [list(p) for p in machine_pairs if p not in truth_pairs],
        "missed_comparable_edges": sorted(
            [e["a"] + "-" + e["b"] for e in truth["edges"]
             if e["a"] in node_pairs and e["b"] in node_pairs
             and tuple(sorted((node_pairs[e["a"]], node_pairs[e["b"]]))) not in set(machine_pairs)]),
        "length_labels_missed": sorted(
            [k for k in want if got.get(k, 0) < want[k]]),
        "ocr_labels_missed": sorted(
            [k for k in want_lab if ocr_labels.get(k, 0) < want_lab[k]]),
    }
    return {
        "node_precision": round(node_prec, 3), "node_recall": round(node_rec, 3),
        "node_tp": tp_n, "node_fp": fp_n, "node_fn": fn_n,
        "edge_precision": round(edge_prec, 3), "edge_recall": round(edge_rec, 3),
        "edge_tp": tp_e, "edge_fp_false_connections": fp_e, "edge_fn": fn_e,
        "comparable_truth_edges": comparable_truth_edges,
        "machine_edges": len(machine_pairs),
        "length_label_accuracy": round(len_acc, 3),
        "length_hit": len_hit, "length_total": sum(want.values()),
        "ocr_label_accuracy": round(ocr_acc, 3),
        "ocr_label_hit": lab_hit, "ocr_label_total": sum(want_lab.values()),
        "refusal_rate": round(refusal_rate, 3),
        "refused_records": refused, "total_records": total_recs,
        "node_pairs": node_pairs,
        "errors": errors,
    }
