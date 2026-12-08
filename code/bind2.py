# -*- coding: utf-8 -*-
"""绑定与参数化第二轮：只吃trace2逻辑图+OCR结果（需求R13/R24）。

相对首跑(bind.py)的改进：
- 编号绑定候选只留逻辑节点（收缩后），假节点大减，候选相近仍拒识；
- 度数2链合并：先绑N/IP标签，再把无标签的度数2逻辑节点串成工程段
  （带N/IP标签的度数2节点如N58/N7不合并，防误合并，需求R5）；
- IPS/C切段建分段点（Q8/Q9已定2026-12-05，需求v8 R34改版）；
  太远/太近弧端不切，只记段上位置；C1包覆物代码不切（Q1）；
- 长度绑定方向改用段两端连线方向（像素链无序，端点方向更稳），
  冲突不自动选，无字记未识别不写0（GPT问45）。

第五轮v4整改：
- R42长度双状态：OCR识别状态与长度绑定状态分开；Q11段长+mm+不含
  点外余量已定（2026-12-05），绑定最高仍只到候选绑定，禁止自动
  写确定段长、禁止标自动通过；候选记录含文字框/原文/置信度/
  候选边/距离/方向评分（投影点局部切线夹角）/竞争情况。
- R33三层模型：输出Connector/Port/Edge字段与唯一ID，连接器侧端点
  引用port_id；Port位置未确认（Q6）时关联边不标确定。
- R41：topology_kind=候选拓扑时全部节点/边状态封顶待确认。
- Q4（已定 2026-12-06）：中文功能名纳入识别——OCR 认出的中文
  功能名候选按近 IP 标签+唯一性绑到 Connector.function_name
  （只到候选绑定）；技术要求文字（TECHREQ）明确不提取。
"""
import math

import bind as bind1
import config
import semantics_q5q11


def _degrees(logical, arcs):
    """逻辑节点度数（关联弧数）。"""
    deg = {n["key"]: 0 for n in logical}
    for a in arcs:
        for k in a["keys"]:
            if k in deg:
                deg[k] += 1
    return deg


def merge_degree2_chains(logical, arcs, protected_keys):
    """度数2链合并：无标签逻辑分支节点（度数=2）串联两弧成一段。

    protected_keys为已绑N/IP标签的节点键，不合并。返回 (保留节点键集, 合并后弧, 合并数)。
    弧像素链直接拼接（叠加图按点绘制，不依赖像素顺序）。
    """
    node_by_key = {n["key"]: n for n in logical}
    arcs = [dict(a) for a in arcs if not a["spur"]]
    merged = 0
    while True:
        deg = {}
        adj = {}
        for ai, a in enumerate(arcs):
            for k in a["keys"]:
                deg[k] = deg.get(k, 0) + 1
                adj.setdefault(k, []).append(ai)
        target = None
        for k, d in deg.items():
            if d == 2 and k[0] == "L" and k not in protected_keys \
                    and len(adj[k]) == 2 and adj[k][0] != adj[k][1]:
                target = k
                break
        if target is None:
            break
        a1, a2 = arcs[adj[target][0]], arcs[adj[target][1]]
        others = []
        for a in (a1, a2):
            others += [k for k in a["keys"] if k != target]
        if len(others) != 2:
            break
        n = node_by_key[target]
        new_arc = {"pixels": a1["pixels"] + [(int(round(n["y"])), int(round(n["x"])))]
                   + a2["pixels"],
                   "keys": others, "n_px": a1["n_px"] + a2["n_px"] + 1, "spur": False}
        arcs = [a for i, a in enumerate(arcs) if i not in adj[target]] + [new_arc]
        merged += 1
    keep = set()
    for a in arcs:
        keep.update(a["keys"])
    return keep, arcs, merged


def _in_rects(cx, cy, rects):
    """点是否落在表格矩形内（长度候选排除表格数字，GPT问37）。"""
    if not rects:
        return False
    return any(x <= cx <= x + w and y <= cy <= y + h for (x, y, w, h) in rects)


def _bind_function_names(classified, scale=1.0, table_rects=None,
                         notes_rects=None):
    """中文功能名绑定（Q4 已定 2026-12-06，需求 v10）。

    输入 classified（bind1.classify 分类结果，含 category/
    normalized/cx/cy/low_conf）；scale=px_per_unit/8（阈值按
    渲染尺度缩放，与本文件其它阈值同口径）；table_rects 为
    表格/标题栏矩形（表内中文不参与绑定）；notes_rects 为
    技术要求区矩形（区内文字按 Q4 不提取，留 pending 痕）。返回
    (bound, pending_items)：
    - bound: {IP标签文本: {"text": 功能名, "dist_px": 距离}}
    - pending_items: 待确认记录（function_name_unbound /
      function_name_conflict / function_name_merged_fragments），
      带原因与证据，不猜。
    判据：功能名候选（FUNCNAME，非低置信，不在表格区）到 IP
    标签（IP 类，非低置信，按标签文本分组取最近距）最近距
    <= config.FUNC_NAME_BIND_MAX_PX×scale 且第二近的不同 IP
    标签距 >= 最近距 × config.FUNC_NAME_CLOSE_RATIO 才算唯一
    候选。同一 IP 的多个候选先按「同一印刷文字重复读」合并：
    以最长文本为锚，与锚同一印刷（OCR 框 aabb 交叠占较小框
    >= config.FUNC_NAME_BOX_OVERLAP_MIN；无框时兜底：文本互为
    包含且中心距 <= FUNC_NAME_SAME_TEXT_PX×scale，或中心距
    <= 同阈值一半且同行 |dy| <= 阈值一半）才并入锚组，防
    链式扩张；合并留 pending 痕。合并后仍多组 → 冲突不绑
    （R24 不自动选）。技术要求文字（TECHREQ）已在 classify
    分开，不进此函数（Q4 明确不提取）。
    已知启发式边界（双审 2026-12-06）：任意 ≥2 汉字文字近
    IP 都可能成候选，靠表格区排除+标注词/技术要求词排除+
    候选绑定封顶兜底，不冒充确定名。
    """
    bind_max = config.FUNC_NAME_BIND_MAX_PX * scale
    same_text = config.FUNC_NAME_SAME_TEXT_PX * scale
    ip_dists = {}  # IP标签文本 -> [(cx, cy), ...]
    for it in classified:
        if it["category"] == "IP" and not it["low_conf"]:
            ip_dists.setdefault(it["normalized"], []).append((it["cx"], it["cy"]))
    bound = {}
    pending_items = []
    candidates = {}  # IP标签文本 -> [(text, dist, cx, cy)]
    for it in classified:
        if it["category"] != "FUNCNAME" or it["low_conf"]:
            continue
        if _in_rects(it["cx"], it["cy"], table_rects):
            continue  # 表格/标题栏内中文不绑（双审🟡-1）
        if _in_rects(it["cx"], it["cy"], notes_rects):
            # 技术要求区内文字一律不提取（Q4；GPT 第九轮 P1-02：
            # 按区域排除，不只靠 TECHREQ 关键词），留痕不静默。
            pending_items.append({
                "kind": "function_name_excluded_notes_zone",
                "text": it["normalized"],
                "reason": "位于技术要求区（CAT_NOTES），按 Q4 不提取",
                "cx": it["cx"], "cy": it["cy"]})
            continue
        per_label = []
        for lab, pts in ip_dists.items():
            d = min(math.hypot(it["cx"] - x, it["cy"] - y) for x, y in pts)
            per_label.append((d, lab))
        per_label.sort()
        if not per_label or per_label[0][0] > bind_max:
            pending_items.append({
                "kind": "function_name_unbound", "text": it["normalized"],
                "reason": "无 IP 标签在绑定半径内",
                "nearest_px": round(per_label[0][0], 1) if per_label else None,
                "cx": it["cx"], "cy": it["cy"]})
            continue
        if len(per_label) > 1 and \
                per_label[1][0] < per_label[0][0] * config.FUNC_NAME_CLOSE_RATIO:
            pending_items.append({
                "kind": "function_name_unbound", "text": it["normalized"],
                "reason": "两个 IP 标签相近，不唯一",
                "candidates": [per_label[0][1], per_label[1][1]],
                "dists_px": [round(per_label[0][0], 1), round(per_label[1][0], 1)],
                "cx": it["cx"], "cy": it["cy"]})
            continue
        candidates.setdefault(per_label[0][1], []).append(
            (it["normalized"], round(per_label[0][0], 1), it["cx"], it["cy"],
             it.get("aabb")))

    def _same_print(a, b):
        """两候选是否同一印刷文字的重复读。主判据 OCR 框交叠；
        无框兜底中心距（包含+距<=same_text，或距<=same_text/2
        且同行）。"""
        if a[4] and b[4]:
            ax0, ay0, ax1, ay1 = a[4]
            bx0, by0, bx1, by1 = b[4]
            iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
            ih = max(0.0, min(ay1, by1) - max(ay0, by0))
            inter = iw * ih
            smaller = min((ax1 - ax0) * (ay1 - ay0),
                          (bx1 - bx0) * (by1 - by0))
            return smaller > 0 and \
                inter / smaller >= config.FUNC_NAME_BOX_OVERLAP_MIN
        d = math.hypot(a[2] - b[2], a[3] - b[3])
        if a[0] in b[0] or b[0] in a[0]:
            return d <= same_text
        return d <= same_text / 2 and abs(a[3] - b[3]) <= same_text / 2

    for lab, cands in candidates.items():
        # 同一印刷文字的重复读合并（OCR 碎片/局部读）：以最长
        # 文本为锚（同长取最近），与锚同一印刷才并入锚组，不
        # 链式扩张（双审复审 2026-12-06）；锚组外每个候选自成
        # 一组。合并留 pending 痕不静默；多组 → 冲突不绑。
        anchor = max(cands, key=lambda c: (len(c[0]), -c[1]))
        group = [anchor] + [c for c in cands
                            if c is not anchor and _same_print(c, anchor)]
        rest = [c for c in cands if c not in group]
        reps = [anchor] + rest
        if len(group) > 1:
            pending_items.append({
                "kind": "function_name_merged_fragments", "label": lab,
                "texts": [c[0] for c in group],
                "chosen": anchor[0],
                "reason": "同一印刷文字重复读合并取最长（候选绑定，"
                          "待人工确认）"})
        if len(reps) == 1:
            bound[lab] = {"text": reps[0][0], "dist_px": reps[0][1]}
        else:
            pending_items.append({
                "kind": "function_name_conflict", "label": lab,
                "candidates": list(dict.fromkeys(c[0] for c in reps)),
                "reason": "同 IP 标签多个功能名候选，不自动选（R24）"})
    return bound, pending_items


def build_entities2(trace_res, ocr_items, px_per_unit, bbox=None, table_rects=None,
                    topology_kind="正式拓扑", notes_rects=None):
    """建参数化实体（第二轮，第五轮按v4整改）。返回 dict + bind_stats。

    topology_kind："正式拓扑" 或 "候选拓扑（未确认语义）"（需求R41）。
    候选拓扑下全部节点/边状态封顶待确认，不生成确定边。"""
    if bbox is None:
        raise ValueError("build_entities2: bbox 必传（ACC-1），不许读全局")
    scale = px_per_unit / 8.0
    logical = list(trace_res["logical_nodes"])  # 浅拷贝：切段要追加新节点，不改输入
    arcs_all = trace_res["arcs"]
    pending = list(trace_res.get("text_breaks", []))
    # OCR分类（复用首跑分类器）
    classified = []
    for it in ocr_items:
        cat, norm = bind1.classify(it["text"])
        classified.append({**it, "category": cat, "normalized": norm,
                           "low_conf": it["confidence"] < config.OCR_CONF_MIN})
    # ---- 编号绑定：候选只留逻辑分支节点（kind=J），骨架端点不参与 ----
    # 端点多为断口/毛刺，混入候选会与真节点等距导致全拒识（首跑病灶④）；
    # IP端头⊙收缩后为度数1的逻辑分支节点，仍在候选内。
    cand = [(n["key"], n["y"], n["x"]) for n in logical if n["kind"] == "J"]
    label_of = {}
    # 一点两名（2026-12-05 21:16 定：IP21/IPS04 同一小圈）：只限
    # IP+IPS 组合只建一个节点、两名都记，副名存 extra_labels，
    # 主名仍在 label_of；同类别两名与未确认异类组合仍冲突待确认
    # （R8，双审收窄）。判别须对主名+全部副名逐一过
    # merge_point_labels，防第二副名同类冲突被吞（双审🔴）。
    extra_labels = {}

    def _point_label_verdict(key, normalized, cat):
        """新标签落到已有节点时的总判别：duplicate/conflict/alias/bind。"""
        existing = []
        if key in label_of:
            existing.append((label_of[key][0], label_of[key][1]))
        existing += [(e[0], e[1]) for e in extra_labels.get(key, [])]
        if not existing:
            return "bind"
        verdicts = [semantics_q5q11.merge_point_labels(e, (normalized, cat))
                    ["action"] for e in existing]
        if "duplicate" in verdicts:
            return "duplicate"
        if "conflict" in verdicts:
            return "conflict"
        return "alias"
    label_items = {"IPS": [], "C": []}
    bind_max = config.LABEL_BIND_MAX_PX * scale
    for it in classified:
        cat = it["category"]
        if cat not in ("N", "IP", "IPS", "C"):
            continue
        if it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_label", "text": it["normalized"],
                            "confidence": it["confidence"], "cx": it["cx"], "cy": it["cy"]})
            continue
        if cat in ("IPS", "C"):
            label_items[cat].append(it)
            continue
        dists = sorted(((math.hypot(it["cx"] - x, it["cy"] - y), k) for k, y, x in cand))
        if not dists or dists[0][0] > bind_max:
            pending.append({"kind": "label_no_node", "text": it["normalized"],
                            "nearest_px": round(dists[0][0], 1) if dists else None})
            continue
        if len(dists) > 1 and dists[1][0] <= dists[0][0] * config.CANDIDATE_CLOSE_RATIO \
                and dists[1][0] <= bind_max:
            pending.append({"kind": "label_ambiguous_node", "text": it["normalized"],
                            "candidates": [str(dists[0][1]), str(dists[1][1])],
                            "dists_px": [round(dists[0][0], 1), round(dists[1][0], 1)]})
            continue
        key = dists[0][1]
        if key in label_of:
            action = _point_label_verdict(key, it["normalized"], cat)
            if action == "alias":
                extra_labels.setdefault(key, []).append(
                    (it["normalized"], cat, it))
                pending.append({"kind": "node_two_names", "node": str(key),
                                "labels": [label_of[key][0], it["normalized"]],
                                "note": "一点两名（IP+IPS已定组合），留痕审计"})
                continue
            if action == "duplicate":
                pending.append({"kind": "label_duplicate_same_node",
                                "node": str(key), "text": it["normalized"],
                                "cx": it["cx"], "cy": it["cy"]})
                continue
            pending.append({"kind": "node_multi_label", "node": str(key),
                            "labels": [label_of[key][0]] + [e[0] for e in extra_labels.get(key, [])]
                            + [it["normalized"]]})
            continue
        label_of[key] = (it["normalized"], cat, it)
    # 正式拓扑不切段（R41：切段只进候选拓扑，转工程确认人工，
    # 审查🟡-1）；正式模式下既有锚点切点不保护、随度数2合并剥离
    # 并记 pending（审查🟢R-3，防候选trace误配正式kind泄漏）。
    formal_no_cut = (topology_kind == "正式拓扑")
    if formal_no_cut:
        n_anchor_cut = sum(1 for n in logical if n.get("anchor_cut"))
        if n_anchor_cut:
            pending.append({"kind": "formal_anchor_cut_stripped",
                            "count": n_anchor_cut,
                            "note": "正式拓扑剥离锚点切点（R41）"})
    # ---- 度数2链合并（带标签节点+锚点切点受保护，审查🔴-1/🟢R-2）----
    protected = set(label_of.keys())
    if not formal_no_cut:
        protected |= {n["key"] for n in logical if n.get("anchor_cut")}
    keep_keys, arcs, n_merged = merge_degree2_chains(
        logical, arcs_all, protected)
    # ---- IPS/C切段建分段点（Q8/Q9已定2026-12-05，R34改版）----
    # 标签中心落在合并后弧上（距弧<=ANCHOR_ON_ARC_PX）且不近弧端
    # 时切弧，新节点绑该IPS/C标签；太远/太近端/C1不切，进on_segment
    # 记录（cut=False+原因）。切点坐标取弧上投影像素（线穿过处），
    # 标签中心另记在on_segment条目中（双存口径）。
    segment_point_cuts = []
    on_segment = []
    next_l = max([k[1] for k in (n["key"] for n in logical)
                  if k[0] == "L"], default=-1) + 1
    cut_tol = config.ANCHOR_ON_ARC_PX * scale
    # 标签先绑已有锚点切点（trace4 已切，审查🔴-1b）：标签中心
    # 距切点节点 <=LABEL_BIND_MAX_PX 且无竞争时只补标签不重切。
    anchor_cut_nodes = [n for n in logical
                        if n.get("anchor_cut")
                        and n.get("anchor_kind") in ("IPS", "C")
                        and n["key"] in keep_keys]
    bound_to_anchor = set()
    seen_cut_labels = set()
    anchor_bind_max = config.SEM_ANCHOR_LABEL_BIND_MAX_PX * scale
    if not formal_no_cut:
        for cat in ("IPS", "C"):
            for it in label_items[cat]:
                if not semantics_q5q11.is_segment_point_label(cat, it["normalized"]):
                    continue
                dists = sorted(
                    (math.hypot(it["cx"] - n["x"], it["cy"] - n["y"]), n["key"])
                    for n in anchor_cut_nodes
                    if n.get("anchor_kind") == cat
                    and label_of.get(n["key"], (None, None))[1] not in ("IPS", "C"))
                if not dists or dists[0][0] > anchor_bind_max:
                    continue
                if len(dists) > 1 and dists[1][0] <= dists[0][0] * config.CANDIDATE_CLOSE_RATIO \
                        and dists[1][0] <= anchor_bind_max:
                    continue  # 两切点相近待确认（R24）
                key = dists[0][1]
                # 一点两名：切点已有 IP 主名时 IPS 只作副名记同一
                # 节点（IP21/IPS04 例）；判别走统一 verdict（主名+
                # 副名全查），同类冲突不绑、记 pending 待确认
                action = _point_label_verdict(key, it["normalized"], cat)
                if action == "conflict":
                    pending.append({
                        "kind": "node_multi_label", "node": str(key),
                        "labels": [label_of[key][0]] + [e[0] for e in extra_labels.get(key, [])]
                            + [it["normalized"]]})
                    bound_to_anchor.add(id(it))
                    seen_cut_labels.add(it["normalized"])
                    on_segment.append({
                        "label": it["normalized"], "category": cat,
                        "arc_index_at_cut": None,
                        "dist_px": round(dists[0][0], 1),
                        "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                        "cut": False, "node_key": str(key),
                        "note": "锚点切点已有同类/未确认异类标签，冲突待确认不绑"})
                    continue
                two_names = action == "alias"
                if two_names:
                    extra_labels.setdefault(key, []).append(
                        (it["normalized"], cat, it))
                    pending.append({"kind": "node_two_names", "node": str(key),
                                    "labels": [label_of[key][0],
                                               it["normalized"]],
                                    "note": "一点两名（IP+IPS已定组合），留痕审计"})
                elif action == "bind":
                    label_of[key] = (it["normalized"], cat, it)
                # duplicate：同名已绑，不重复记 on_segment
                if action == "duplicate":
                    pending.append({"kind": "label_duplicate_same_node",
                                    "node": str(key), "text": it["normalized"],
                                    "cx": it["cx"], "cy": it["cy"]})
                    bound_to_anchor.add(id(it))
                    seen_cut_labels.add(it["normalized"])
                    continue
                bound_to_anchor.add(id(it))
                seen_cut_labels.add(it["normalized"])
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None,
                    "dist_px": round(dists[0][0], 1),
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": True, "node_key": str(key),
                    "note": ("一点两名：绑到已有IP标签节点，不重复切"
                             "（2026-12-05定）" if two_names else
                             "绑到trace4锚点切点节点，不重复切（Q8/Q9）")})
    for cat in ("IPS", "C"):
        for it in label_items[cat]:
            if id(it) in bound_to_anchor:
                continue
            if it["normalized"] in seen_cut_labels:
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "同编号重复出现，不重复切段，待确认（审查🟢-6）"})
                continue
            seen_cut_labels.add(it["normalized"])
            if formal_no_cut:
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "正式拓扑不切段（R41），只记段上位置，转工程确认人工"})
                continue
            if not semantics_q5q11.is_segment_point_label(cat, it["normalized"]):
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": None, "dist_px": None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "note": "C/C1为包覆物代码（Q1，两种已定2026-12-05），不作卡扣切段"})
                continue
            tol_it = (config.SEM_CLIP_LABEL_ON_ARC_PX * scale if cat == "C"
                      else cut_tol)
            node_xy = {n["key"]: (n["x"], n["y"]) for n in logical}
            hits = []
            for ai, a in enumerate(arcs):
                if a["keys"][0] == a["keys"][1]:
                    continue  # 环形弧不切（审查🟢R-5）
                hit = semantics_q5q11.find_cut_index(
                    a["pixels"], it["cx"], it["cy"], tol_it,
                    end_margin_px=max(1, int(config.SEM_CUT_END_MARGIN_PX * scale)),
                    start_xy=node_xy.get(a["keys"][0]))
                if hit is not None:
                    hits.append((hit[1], ai, hit[0]))
            hits.sort()
            # 两弧相近拒识不切（R24，审查🟡-2）
            ambiguous = (len(hits) > 1 and hits[1][0]
                         <= hits[0][0] * config.CANDIDATE_CLOSE_RATIO)
            best = hits[0] if hits and not ambiguous else None
            if best is None:
                best_arc, best_d, best_pi = None, 1e18, None
                for ai, a in enumerate(arcs):
                    d, pi2 = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
                    if d < best_d:
                        best_d, best_arc, best_pi = d, ai, pi2
                note = ("两弧相近待确认，不强选（R24）" if ambiguous
                        else "距弧超容差或太近弧端，未切段（Q8/Q9切段判据），只记段上位置")
                # 太近弧端不切时标签回绑弧端既有节点（卡扣在连接
                # 处，审查🟡-7）：投影点在排序链端边际内且端节点
                # 无标签时绑上，身份不丢。
                bound_end = None
                if not ambiguous and best_arc is not None and best_d <= tol_it:
                    arc0 = arcs[best_arc]
                    node_xy0 = {n["key"]: (n["x"], n["y"]) for n in logical}
                    ordered0 = semantics_q5q11.order_arc_pixels(
                        arc0["pixels"], start_xy=node_xy0.get(arc0["keys"][0]))
                    margin0 = max(1, int(config.SEM_CUT_END_MARGIN_PX * scale))
                    near_i = min(range(len(ordered0)), key=lambda i: (
                        (ordered0[i][1] - it["cx"]) ** 2
                        + (ordered0[i][0] - it["cy"]) ** 2))
                    # 按投影像素距两端节点坐标判端（审查🔴R-1），
                    # 不用链下标方向
                    py0, px0 = ordered0[near_i]
                    d_ends = []
                    for kk in arc0["keys"]:
                        ex, ey = node_xy0.get(kk, (px0, py0))
                        d_ends.append(math.hypot(px0 - ex, py0 - ey))
                    near_end = (near_i < margin0
                                or near_i > len(ordered0) - 1 - margin0)
                    if near_end:
                        bound_end = arc0["keys"][0] if d_ends[0] <= d_ends[1] \
                            else arc0["keys"][1]
                    if bound_end is not None and bound_end not in label_of:
                        label_of[bound_end] = (it["normalized"], cat, it)
                        note = "太近弧端不切，标签回绑弧端节点（连接处卡扣/IPS，Q9）"
                    elif bound_end is not None and _point_label_verdict(
                            bound_end, it["normalized"], cat) == "alias":
                        # 一点两名（只限 IP+IPS）：端节点已有 IP 主名
                        # 时 IPS 作副名记同一节点，不冲突、不覆盖
                        extra_labels.setdefault(bound_end, []).append(
                            (it["normalized"], cat, it))
                        pending.append({"kind": "node_two_names",
                                        "node": str(bound_end),
                                        "labels": [label_of[bound_end][0],
                                                   it["normalized"]],
                                        "note": "一点两名（IP+IPS已定组合），留痕审计"})
                        note = "太近弧端不切，一点两名回绑弧端节点（2026-12-05定）"
                    elif bound_end is not None and _point_label_verdict(
                            bound_end, it["normalized"], cat) == "duplicate":
                        pending.append({"kind": "label_duplicate_same_node",
                                        "node": str(bound_end),
                                        "text": it["normalized"],
                                        "cx": it["cx"], "cy": it["cy"]})
                        note = "太近弧端不切，同名标签已在弧端节点，重复留痕"
                    elif bound_end is not None:
                        # 端节点已有同类编号：不覆盖，记冲突待确认
                        # （审查🔴R-1 探针同型；异类走上面 alias）
                        pending.append({
                            "kind": "end_node_multi_label",
                            "node": str(bound_end),
                            "labels": [label_of[bound_end][0]] + [e[0] for e in extra_labels.get(bound_end, [])]
                                        + [it["normalized"]]})
                        note = "太近弧端不切，弧端节点已有编号，标签冲突待确认"
                        bound_end = None
                    else:
                        bound_end = None
                on_segment.append({
                    "label": it["normalized"], "category": cat,
                    "arc_index_at_cut": best_arc,
                    "dist_px": round(best_d, 1) if best_arc is not None else None,
                    "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                    "cut": False,
                    "node_key": str(bound_end) if bound_end is not None else None,
                    "note": note})
                continue
            _, ai, pi = best
            arc = arcs[ai]
            node_xy = {n["key"]: (n["x"], n["y"]) for n in logical}
            ordered = semantics_q5q11.order_arc_pixels(
                arc["pixels"], start_xy=node_xy.get(arc["keys"][0]))
            py, px = ordered[pi]
            new_key = ("L", next_l)
            next_l += 1
            # 双坐标（R34，审查🟡-3）：线穿过处=弧上投影像素；
            # 实体中心 bind2 侧拿不到（OCR 文字中心不是实体中心），
            # 记 None 待锚点/眼圈检测补，不冒充。
            logical.append({"key": new_key, "kind": "J",
                            "y": float(py), "x": float(px),
                            "entity_center_px": None,
                            "on_line_px": [float(px), float(py)],
                            "n_junction_px": 0, "diameter_px": 0.0})
            label_of[new_key] = (it["normalized"], cat, it)
            k1, k2 = arc["keys"][0], arc["keys"][1]
            pa, pb = semantics_q5q11.split_arc_pixels(
                arc["pixels"], pi, start_xy=node_xy.get(arc["keys"][0]))
            arcs[ai:ai + 1] = [
                {"pixels": pa, "keys": [k1, new_key], "n_px": len(pa),
                 "spur": False},
                {"pixels": pb, "keys": [new_key, k2], "n_px": len(pb),
                 "spur": False}]
            keep_keys.add(new_key)
            segment_point_cuts.append({
                "label": it["normalized"], "category": cat,
                "node_key": str(new_key), "dist_px": round(best[0], 1),
                "arc_keys": [str(k1), str(k2)]})
            on_segment.append({
                "label": it["normalized"], "category": cat,
                "arc_index_at_cut": ai, "dist_px": round(best[0], 1),
                "cx": it["cx"], "cy": it["cy"], "status": "待确认",
                "cut": True, "node_key": str(new_key),
                "note": "已切段建分段点（Q8/Q9已定2026-12-05）"})
    # 合并后度数
    deg = {}
    for a in arcs:
        for k in a["keys"]:
            deg[k] = deg.get(k, 0) + 1
    node_keys = [n["key"] for n in logical if n["key"] in keep_keys and deg.get(n["key"], 0) > 0]
    by_key = {n["key"]: n for n in logical}
    node_keys.sort(key=lambda k: bind1.px_to_drawing(by_key[k]["x"], by_key[k]["y"], px_per_unit, bbox))
    mid = {k: "ND%03d" % (i + 1) for i, k in enumerate(node_keys)}
    nodes = []
    for k in node_keys:
        n = by_key[k]
        dx, dy = bind1.px_to_drawing(n["x"], n["y"], px_per_unit, bbox)
        lab = label_of.get(k)
        if lab and lab[1] == "N":
            # Q5：汇合点是分支点；度数2带N编号是分段点（N58/N7）；
            # 度数<=1 带N编号 Q5 未覆盖→待确认（审查🟡-4）
            ntype = semantics_q5q11.judge_n_node(int(deg[k]), True)["kind"]
            status = "自动通过" if ntype != "待确认" else "待确认"
        elif lab and lab[1] in ("IPS", "C"):
            ntype, status = "分段点", "自动通过"  # Q8/Q9已定（候选拓扑下封顶待确认）
        elif n.get("anchor_cut") and n.get("anchor_kind") in ("IPS", "C"):
            # trace4 锚点切点未绑到 OCR 标签：仍是分段点，编号未识别
            ntype, status = "分段点", "待确认"
        elif lab and lab[1] == "IP":
            # Q7 判法已定（按实际小圈数，2026-12-05），Q6 没圆情况
            # 未定版前端口恒待确认（开关接判据，审查🟢R-4）
            ntype = "连接器端口"
            status = ("自动通过" if (config.SEM_Q6_PORT_BASIS_CONFIRMED
                                     and config.SEM_Q7_PORT_COUNT_CONFIRMED)
                      else "待确认")
        else:
            ntype, status = "待确认", "待确认"
        if topology_kind != "正式拓扑":
            status = "待确认"  # R41：候选拓扑不生成确定状态
        nodes.append({
            "machine_id": mid[k], "key": str(k), "kind": n["kind"],
            "drawing_label": lab[0] if lab else "未识别",
            # 一点两名：主名+副名全记（IP21/IPS04 型）；无副名时
            # labels 只含主名（未识别时为空表）
            "labels": ([lab[0]] if lab else [])
                      + [e[0] for e in extra_labels.get(k, [])],
            "alias_labels": [e[0] for e in extra_labels.get(k, [])],
            # 副名含 IPS/C 时分段点角色不丢（双审🟡-2：type 只看
            # 主名，副名身份另记此字段）
            "also_segment_point": any(
                e[1] in ("IPS", "C") for e in extra_labels.get(k, [])),
            "type": ntype, "status": status,
            "degree": int(deg[k]),
            "px": [round(float(n["x"]), 1), round(float(n["y"]), 1)],
            "drawing_xy": [round(dx, 1), round(dy, 1)],
            "name": "未识别",
            "junction_px_merged": n["n_junction_px"],
            "zone_diameter_px": n["diameter_px"],
            # 候选锚点溯源（R41）：正式拓扑恒None/False；候选拓扑记吸附/切弧来源
            "entity_center_px": n.get("entity_center_px"),
            "on_line_px": n.get("on_line_px"),
            "anchor_id": n.get("anchor_id"),
            "anchor_kind": n.get("anchor_kind"),
            "anchor_snapped": bool(n.get("anchor_snapped")),
            "anchor_cut": bool(n.get("anchor_cut")),
            "topology_kind": topology_kind,
        })
    # IPS/C段上记录已在切段步生成（on_segment，含cut标志），此处不重复
    _caliber = semantics_q5q11.length_caliber()  # Q11口径单点调用（审查🟢-1）
    # ---- 段表+长度绑定（R42双状态：OCR识别状态与绑定状态分开）----
    # 表格区内数字不作长度候选（GPT问37）；低置信数字进候选但绑定只到待确认。
    int_items = [it for it in classified if it["category"] == "INT"
                 and not _in_rects(it["cx"], it["cy"], table_rects)]
    for it in classified:
        if it["category"] == "INT" and it["low_conf"]:
            pending.append({"kind": "ocr_low_conf_int", "text": it["normalized"],
                            "confidence": it["confidence"]})
    band = config.LENGTH_BAND_PX * scale
    # 先逐段收集候选（距离+投影点局部切线方向评分），再反算竞争情况
    seg_cands = []  # 每段 [(item, dist_px, angle_diff_deg)]
    for a in arcs:
        cands = []
        for it in int_items:
            d, idx = bind1.point_to_arc_dist(it["cx"], it["cy"], a["pixels"])
            if d <= band:
                ad = bind1.angle_diff(it["angle_deg"],
                                      bind1.arc_direction_deg(a["pixels"], idx))
                if ad <= config.LENGTH_ANGLE_MAX_DEG:
                    cands.append((it, round(d, 1), round(ad, 1)))
        seg_cands.append(cands)
    text_to_segs = {}  # id(item) -> [seg_id,...]（同一文字落多边=竞争）
    for ai, cands in enumerate(seg_cands):
        for it, _, _ in cands:
            text_to_segs.setdefault(id(it), []).append("SEG%03d" % (ai + 1))
    segments = []
    for ai, a in enumerate(arcs):
        keys = [k for k in a["keys"] if k in mid]
        seg_id = "SEG%03d" % (ai + 1)
        # R42：Q11段长+mm+不含余量已定，仍禁止自动确定段长/
        # 自动通过。length恒None（确定值），候选值单独存
        # length_candidate_value，状态最高候选绑定。
        length, lsrc, lstat = None, "未识别", "未识别"
        length_candidate_value, length_label_text = None, None
        length_ocr_status, length_candidates = "未认出", []
        cands = seg_cands[ai] if len(keys) == 2 else []
        for it, d, ad in cands:
            length_candidates.append({
                "text_box": it["box4"], "raw_text": it["text"],
                "normalized": it["normalized"], "confidence": it["confidence"],
                "ocr_status": "低置信待确认" if it["low_conf"] else "认出",
                "candidate_seg_id": seg_id, "dist_px": d,
                "direction_score_deg": ad,
                "competing_seg_ids": [s for s in text_to_segs.get(id(it), [])
                                      if s != seg_id],
            })
        if len(cands) == 1 and not cands[0][0]["low_conf"]:
            length_candidate_value = int(cands[0][0]["normalized"])
            length_label_text = cands[0][0]["text"]
            lsrc, lstat, length_ocr_status = "标注", "候选绑定", "认出"
        elif len(cands) == 1:
            lstat, length_ocr_status = "待确认", "低置信待确认"
            length_label_text = cands[0][0]["text"]
        elif len(cands) > 1:
            lstat = "待确认"
            length_ocr_status = ("认出" if any(not c[0]["low_conf"] for c in cands)
                                 else "低置信待确认")
            pending.append({"kind": "length_conflict", "arc_index": ai,
                            "values": [c[0]["normalized"] for c in cands]})
        length_ocr = ({"text": length_label_text,
                       "dist_px": length_candidates[0]["dist_px"],
                       "angle_diff_deg": length_candidates[0]["direction_score_deg"],
                       "confidence": length_candidates[0]["confidence"]}
                      if len(length_candidates) == 1 else
                      ({"conflict": [c["normalized"] for c in length_candidates]}
                       if length_candidates else None))
        pts = a["pixels"][::config.PATH_SAMPLE_STEP]
        if a["pixels"] and a["pixels"][-1] not in pts:
            pts = pts + [a["pixels"][-1]]
        segments.append({
            "seg_id": seg_id,
            "end_nodes": [mid[k] for k in keys],
            "end_keys": [str(k) for k in keys],
            "n_end_nodes": len(keys),
            # R42：length为确定段长，转确定须人工确认前恒None；候选值另存
            "length": length, "length_candidate_value": length_candidate_value,
            "length_label_text": length_label_text,
            "length_source": lsrc, "length_status": lstat,
            "length_ocr_status": length_ocr_status,
            "length_candidates": length_candidates,
            "length_unit": _caliber["unit"],
            "length_caliber": _caliber["caliber"],
            "length_end_allowance_confirmed": _caliber["end_allowance_confirmed"],
            "length_includes_end_allowance": _caliber["includes_end_allowance"],
            "length_ocr": length_ocr,
            "pixel_chain_len": len(a["pixels"]),
            "path_px": [[int(x), int(y)] for y, x in pts],
            # v4：长度未确认+语义未确认，边不标确定/自动通过
            "status": "待确认",
            "topology_kind": topology_kind,
        })
        if len(keys) != 2:
            pending.append({"kind": "segment_end_count", "seg_id": segments[-1]["seg_id"],
                            "n_end_nodes": len(keys)})
    # ---- R33三层模型：Connector -> Port -> Edge ----
    # 每个绑到IP标签的节点建一个Connector+一个Port（位置依据Q6未确认，
    # 按候选拓扑的⊙锚点或逻辑节点位置暂记并标待确认）；同编号多处出现
    # 逐处建实体不合并、报冲突（R8）。Port关联边不标确定（R33/R41）。
    connectors, ports = [], []
    port_of_node = {}
    ip_label_nodes = {}
    for k in node_keys:
        # 实体判定看主名+副名全集（双审🟡-2）：IP 在副名时也建
        # Connector/Port，身份不因绑定顺序丢失
        lab = label_of.get(k)
        ip_text = None
        if lab and lab[1] == "IP":
            ip_text = lab[0]
        else:
            for e in extra_labels.get(k, []):
                if e[1] == "IP":
                    ip_text = e[0]
                    break
        if ip_text:
            ip_label_nodes.setdefault(ip_text, []).append(k)
    for lab_text, ks in ip_label_nodes.items():
        if len(ks) > 1:
            pending.append({"kind": "connector_label_multi_place", "label": lab_text,
                            "nodes": [mid[k] for k in ks],
                            "note": "同编号多处出现，逐处建Connector不合并（R33/R8）"})
    seg_ids_by_node = {}
    for s in segments:
        for nid in s["end_nodes"]:
            seg_ids_by_node.setdefault(nid, []).append(s["seg_id"])
    ip_text_of = {k: t for t, ks in ip_label_nodes.items() for k in ks}
    ci = 0
    for k in node_keys:
        if k not in ip_text_of:
            continue
        lab = (ip_text_of[k], "IP", None)
        ci += 1
        n = by_key[k]
        nid = mid[k]
        dx, dy = bind1.px_to_drawing(n["x"], n["y"], px_per_unit, bbox)
        diam = float(n.get("diameter_px") or 0.0)
        half = diam / 2.0
        bbox_px = [round(float(n["x"]) - half, 1), round(float(n["y"]) - half, 1),
                   round(float(n["x"]) + half, 1), round(float(n["y"]) + half, 1)]
        bx1, by1 = bind1.px_to_drawing(bbox_px[0], bbox_px[3], px_per_unit, bbox)
        bx2, by2 = bind1.px_to_drawing(bbox_px[2], bbox_px[1], px_per_unit, bbox)
        conn_id = "CON%03d" % ci
        port_id = "PORT%03d" % ci
        basis = ("小圈⊙圆心（候选锚点%s，Q6有圆已定2026-12-05）" % n["anchor_id"]
                 if n.get("anchor_kind") == "TERM" else
                 "逻辑节点位置（骨架端头团中心，无小圈待确认，Q6没圆未定版）")
        # Q7 判法接线（双审🟡-3）：本节点即一个实际小圈接入点，
        # 点数按 judge_ip_port_count 记依据，不按名字推断
        port_judge = semantics_q5q11.judge_ip_port_count(
            1 if n.get("anchor_kind") == "TERM" else 0)
        # 接入方向：关联段在该端处的局部切线（有像素证据时填）
        direction = None
        for s in segments:
            if nid in s["end_nodes"] and len(s["path_px"]) >= 2:
                p0 = s["path_px"][0] if s["end_nodes"][0] == nid else s["path_px"][-1]
                p1 = s["path_px"][1] if s["end_nodes"][0] == nid else s["path_px"][-2]
                direction = round(math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])), 1)
                break
        connectors.append({
            "connector_id": conn_id, "drawing_label": lab[0],
            "function_name": "未识别", "function_name_status": "未识别",
            "function_name_dist_px": None,
            "bbox_px": bbox_px,
            "bbox_drawing": [round(bx1, 1), round(by1, 1), round(bx2, 1), round(by2, 1)],
            "bbox_basis": "节点团直径（diameter_px），外形轮廓未单独检出",
            "port_ids": [port_id], "status": "待确认",
            "node_id": nid,
        })
        ports.append({
            "port_id": port_id, "connector_id": conn_id,
            "px": [round(float(n["x"]), 1), round(float(n["y"]), 1)],
            "drawing_xy": [round(dx, 1), round(dy, 1)],
            "position_basis": basis, "direction_deg": direction,
            "port_count_basis": port_judge["reason"],
            "edge_ids": seg_ids_by_node.get(nid, []),
            "status": "待确认", "confirm_record": None,
            "node_id": nid,
        })
        port_of_node[nid] = port_id
    # 中文功能名绑定（Q4 已定 2026-12-06）：唯一候选才填
    # Connector.function_name，状态只到候选绑定（待人工确认），
    # 与长度候选绑定同纪律（R42 思路）；绑不上保持未识别。
    if config.SEM_Q4_FUNCTION_NAME_EXTRACT:
        func_bound, func_pending = _bind_function_names(
            classified, scale=scale, table_rects=table_rects,
            notes_rects=notes_rects)
    else:
        func_bound, func_pending = {}, []
    pending.extend(func_pending)
    # 重复 IP 编号阻断（GPT 第九轮 P2-01）：功能名按标签文本绑定，
    # 同编号对应多个 Connector 时不得把一个功能名复制到多个连接器；
    # 实例级关联完成前整编号阻断并记录冲突。
    _lab_count = {}
    for c in connectors:
        _lab_count[c["drawing_label"]] = \
            _lab_count.get(c["drawing_label"], 0) + 1
    for _lab, _hit in func_bound.items():
        if _lab_count.get(_lab, 0) > 1:
            pending.append({
                "kind": "function_name_blocked_multi_connector",
                "label": _lab, "text": _hit["text"],
                "connector_count": _lab_count[_lab],
                "reason": "同 IP 编号对应多个连接器，功能名按标签文本"
                          "绑定会复制，实例级关联前阻断（GPT 第九轮 "
                          "P2-01）"})
    for c in connectors:
        if _lab_count.get(c["drawing_label"], 0) > 1:
            continue
        hit = func_bound.get(c["drawing_label"])
        if hit:
            c["function_name"] = hit["text"]
            c["function_name_status"] = "候选绑定（待人工确认）"
            c["function_name_dist_px"] = hit["dist_px"]
    # Edge连接器侧端点引用port_id（R33），end_nodes保留兼容旧评价
    for s in segments:
        s["end_refs"] = [{"node_id": nid, "port_id": port_of_node.get(nid)}
                         for nid in s["end_nodes"]]
    return {"nodes": nodes, "segments": segments, "on_segment": on_segment,
            "connectors": connectors, "ports": ports,
            "pending": pending, "ocr_classified": classified,
            "mid": {str(k): v for k, v in mid.items()},
            "topology_kind": topology_kind,
            "bind_stats": {"degree2_merged": n_merged,
                           "segment_point_cuts": segment_point_cuts,
                           "anchor_bound_cuts": len(bound_to_anchor),
                           "labels_bound": len(label_of),
                           "two_name_nodes": len(extra_labels),
                           "arcs_before_merge": len([a for a in arcs_all if not a["spur"]]),
                           "arcs_after_merge": len(arcs),
                           "connectors": len(connectors), "ports": len(ports),
                           "function_names_bound": sum(
                               1 for c in connectors
                               if c["function_name_status"] != "未识别"),
                           "length_candidate_bound": sum(
                               1 for s in segments if s["length_status"] == "候选绑定")}}
