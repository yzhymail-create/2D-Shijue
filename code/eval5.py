# -*- coding: utf-8 -*-
"""指标计算第五轮：按《试点指标计算规范》v2 口径（需求v4）。

与 eval3（v1口径）的差别：
- 长度绑对按R42双状态判：候选绑定状态且候选值与真值标注完全一致
  才算绑对（length字段为确定值，Q11未确认前恒None，不参与判定）；
- 锚点指标不在本模块（anchors.anchor_metrics_one_to_one，规范2.4），
  本模块只补候选拓扑的错误吸附/错误切段独立清单（规范2.4）；
- 节点/边/OCR/拒识/双门槛口径与v1一致（规范v2未改这几项定义）。
不许 import ezdxf；只吃实体表+OCR分类+冻结真值。
"""
import json
import math
from collections import Counter

import bind as bind1
import config

TYPE_MAP = {"branch": ("分支点",), "terminal": ("连接器端头", "连接器端口")}


def load_truth(truth_path):
    with open(truth_path, encoding="utf-8") as f:
        return json.load(f)


def _type_ok(truth_type, machine_type):
    if truth_type == "pending":
        return True
    return machine_type in TYPE_MAP.get(truth_type, ())


def match_nodes_spec(entities, truth):
    """规范2.2贪心配对：候选对按距离升序全局贪心一对一。"""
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
    return [bind1.px_to_drawing(x, y, px_per_unit, bbox) for x, y in seg["path_px"]]


def _passes_other_truth_node(chain_xy, truth_nodes, own_labels):
    """走向判法（规范3.2第二级）：链不得穿过其他关键真值节点25单位内。"""
    for (x, y) in chain_xy:
        for tn in truth_nodes:
            if tn["type"] not in ("branch", "terminal"):
                continue
            if tn["label"] in own_labels:
                continue
            if math.hypot(x - tn["x"], y - tn["y"]) <= config.MATCH_TOL_UNITS:
                return tn["label"]
    return None


def _filter_stats_entries_well_formed(filter_stats):
    """条目形状校验（冷读 C-🟡1，2026-12-10）：params.json 是落盘
    文件，可被手改/旧版本/外部工具写坏；assessed 分支直接取
    s["node_key"]/s["kind"]/s["anchor_id"]，畸形条目会崩。任一条目
    不合形状即返回 False，由调用方按缺失同口径判 not_assessed。"""
    for s in filter_stats.get("anchors_snapped", []):
        if (not isinstance(s, dict)
                or "anchor_id" not in s or "kind" not in s
                or "node_key" not in s):
            return False
    for s in filter_stats.get("term_on_arc_splits", []):
        if not isinstance(s, dict) or "anchor_id" not in s:
            return False
    return True


def anchor_topology_errors(entities, filter_stats, truth, px_per_unit):
    """候选拓扑错误吸附/错误切段独立清单（规范2.4）。

    错误吸附：吸附了锚点的机器节点未与同类真值对象位置匹配
    （N锚点↔branch真值、TERM锚点↔terminal真值）。
    错误切段：切弧新建的机器节点未与terminal真值位置匹配。
    正式拓扑无吸附/切段，返回空清单。

    三态口径（GPT 第十三轮任务 C，2026-12-10：缺失数据绝不能
    输出空清单冒充 0 错误）：
    - 正式拓扑（topology_kind 以“正式”开头）：结构上无锚点吸附/
      切段，assessed=True、status="not_applicable"，清单空、计数 0
      ——这是结构事实，不是“查过无错”；filter_stats 忽略。
    - 候选拓扑 + filter_stats 缺失/不完整（None、非 dict、缺
      anchors_snapped 或 term_on_arc_splits 任一键、值非 list、
      任一条目形状不完整——非 dict 或缺必需键，C-🟡1）：
      assessed=False、status="not_assessed"，wrong_snaps/wrong_cuts/
      wrong_snap_count/wrong_cut_count 全为 None。
    - 候选拓扑 + filter_stats 完整：assessed=True、status="assessed"，
      按原口径复算清单与计数。
    topology_kind 缺失时按候选处理（fail closed：无 kind 默认须有
    数据才评估）。
    """
    kind = entities.get("topology_kind") or ""
    if not isinstance(kind, str):
        return {"assessed": False, "status": "not_assessed",
                "note": "topology_kind 非字符串：未评估，不代表 0 错误",
                "wrong_snaps": None, "wrong_cuts": None,
                "wrong_snap_count": None, "wrong_cut_count": None}
    if kind.startswith("正式"):
        return {"assessed": True, "status": "not_applicable",
                "note": "正式拓扑结构上无锚点吸附/切段（不是查过无错）",
                "wrong_snaps": [], "wrong_cuts": [],
                "wrong_snap_count": 0, "wrong_cut_count": 0}
    if (not isinstance(filter_stats, dict)
            or not isinstance(filter_stats.get("anchors_snapped"), list)
            or not isinstance(filter_stats.get("term_on_arc_splits"), list)
            or not _filter_stats_entries_well_formed(filter_stats)):
        return {"assessed": False, "status": "not_assessed",
                "note": "filter_stats 缺失/不完整/条目形状不完整：未评估，"
                        "不代表 0 错误",
                "wrong_snaps": None, "wrong_cuts": None,
                "wrong_snap_count": None, "wrong_cut_count": None}
    pos_pairs, _, _, _, _, _ = match_nodes_spec(entities, truth)
    inv = {v: k for k, v in pos_pairs.items()}
    truth_cls = {}
    for n in truth["nodes"]:
        if n["type"] == "branch":
            truth_cls[n["label"]] = "N"
        elif n["type"] == "terminal":
            truth_cls[n["label"]] = "TERM"
    by_key = {n["key"]: n for n in entities["nodes"]}
    wrong_snap, wrong_cut = [], []
    for s in filter_stats["anchors_snapped"]:
        node = by_key.get(s["node_key"])
        lab = inv.get(node["machine_id"]) if node else None
        if lab is None or truth_cls.get(lab) != s["kind"]:
            wrong_snap.append({"anchor_id": s["anchor_id"], "kind": s["kind"],
                               "node_key": s["node_key"],
                               "machine_id": node["machine_id"] if node else None,
                               "matched_truth": lab})
    for s in filter_stats["term_on_arc_splits"]:
        node = next((n for n in entities["nodes"]
                     if n.get("anchor_id") == s["anchor_id"] and n.get("anchor_cut")), None)
        lab = inv.get(node["machine_id"]) if node else None
        if lab is None or truth_cls.get(lab) != "TERM":
            wrong_cut.append({"anchor_id": s["anchor_id"],
                              "machine_id": node["machine_id"] if node else None,
                              "matched_truth": lab})
    return {"assessed": True, "status": "assessed",
            "wrong_snaps": wrong_snap, "wrong_cuts": wrong_cut,
            "wrong_snap_count": len(wrong_snap), "wrong_cut_count": len(wrong_cut)}


def evaluate_spec(entities, truth_path, px_per_unit, bbox=None, filter_stats=None):
    if bbox is None:
        raise ValueError("evaluate_spec: bbox 必传（ACC-1）")
    """按指标规范v2算五项+双门槛量（+候选拓扑锚点错误清单）。

    filter_stats：trace4.filter_by_anchors 产出的 anchor_filter_stats
    （须含 anchors_snapped / term_on_arc_splits 两 list）。候选拓扑缺
    它时 anchor_topology_errors 为 not_assessed（清单与计数全 None），
    不输出空清单冒充 0 错误；正式拓扑为 not_applicable（结构上无吸附/
    切段，计数 0）。见 anchor_topology_errors docstring。
    """
    truth = load_truth(truth_path)
    mnodes = entities["nodes"]
    by_mid = {m["machine_id"]: m for m in mnodes}
    pos_pairs, complete, label_missing, type_bad, ties, key_nodes = \
        match_nodes_spec(entities, truth)
    tp_n = len(complete)
    fp_n = len(mnodes) - len(pos_pairs)
    fn_n = len(key_nodes) - tp_n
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
    # 长度：认出（多重集）+绑对（R42：候选绑定且候选值完全一致）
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
        if (s is not None and s.get("length_status") == "候选绑定"
                and s.get("length_candidate_value") is not None
                and int(s["length_candidate_value"]) == int(e["length_label"])):
            len_bound += 1
    # OCR编号：认出（多重集）+绑对
    ocr_labels = Counter(it["normalized"] for it in entities["ocr_classified"]
                         if it["category"] in ("N", "IP", "IPS", "C"))
    want_lab = Counter(n["label"] for n in truth["nodes"]
                       if n["type"] in ("branch", "terminal", "on_segment_pending"))
    lab_hit = sum(min(want_lab[k], ocr_labels.get(k, 0)) for k in want_lab)
    lab_total = sum(want_lab.values())
    lab_bound = len(complete)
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
        "caliber": "试点指标计算规范v2（节点三条件/边端点对+走向/长度候选绑定判绑对/拒识真值分母）",
        "topology_kind": entities.get("topology_kind", "正式拓扑"),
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
        "anchor_topology_errors": anchor_topology_errors(entities, filter_stats, truth, px_per_unit),
    }
