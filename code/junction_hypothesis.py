# -*- coding: utf-8 -*-
"""Junction hypothesis: same-physical-junction grouping + relation-level
verdicts for continuation edges (CE).

GPT 第十三轮独立复审反馈（docs/GPT第十三轮独立复审反馈_main_fad212fa_20261209.md）
§2 P0 / §4 第二步 / §5 任务 A —— 设计阶段产物。

问题：生产代码 ``stitch_pilot.adjudicate_continuation_conflicts()``
把同一 ``(global_arc, end)`` 被 >=2 条不同 CE 附着直接判为互斥竞争，
``_bx_candidate_status()`` 把同一 BX 的多簇候选全部降 candidate。
真实路径图允许 T/Y 形多分支节点：一个弧端点 / 弧内一点可以是同一
物理节点、连不止一条弧。当前规则没有先判断多条 CE 的对侧附着是否
落在同一物理节点。

本模块只做「判定层」的设计验证，不接入生产流程：
- 不 import stitch_pilot / config / 任何生产 adjudication；
- 不改任何阈值、不改任何生产函数；
- 输入：CE 列表（与生产 CE 同形，见 ``CE_FIELDS``）+ 附着点；
- 输出：junction 分组（同一物理交汇点）与每组关系判定。

核心概念
----------
- claim（附着声明）：一条 CE 在一侧（a/b）对一条全局弧的附着。
  端点附着：``end`` 为 ``"a"``/``"b"``；内部附着：``end`` 为
  ``"interior"`` 且有 ``arc_length_pos_px``。位置证据优先用
  ``point_drawing``（整图坐标，图纸单位）。
- junction hypothesis（交汇点假设）：位置上互相印证的一组 claim。
  分组用 complete-link 聚类（簇内任意两点距离 <= 容差），与生产
  ``_vj_position_clusters`` 同语义，杜绝链式扩张。
- relation（关系）：一条 CE 连接的两条全局弧（无序弧对）。同一
  物理接续被多 tile / 多 BX 重复报告时，多条 CE 属同一 relation，
  只留一条 canonical，其余 supporting。
- verdict（关系判定，每组一个）：
  ``single_connection``（单条接续，无争议）、
  ``legal_multi_branch``（合法多分支）、
  ``duplicate_observation``（重复观测）、
  ``mutual_conflict``（互斥竞争）、
  ``undecidable``（无法区分 + 缺失证据）。

单位（重要，易错点）
------------------
- ``point_drawing`` 用图纸单位；``arc_length_pos_px`` 用 px。
  主跑分辨率 ``PX_PER_UNIT = 8.0``（config.py），即 2.0 单位 = 16 px。
- 位置容差 ``pos_tol_units``（图纸单位，默认 2.0，与现行
  ``STITCH_JUNCTION_TOL_UNITS`` / ``STITCH_BX_MATCH_TOL_UNITS``
  同量级）只用于整图坐标距离；弧长容差 ``arc_pos_tol_px``
  （px，默认 16.0，与现行 ``STITCH_CONT_CONFLICT_POS_TOL_PX``
  同量级）只用于同一弧上的弧长位置比较。两者不得混用。
- 默认值只是「沿用现行试点值、便于对照」，不是标定结论。
  标定见设计文档 §7：标定集建好之前不得凭本模块改生产阈值。

判定规则（按优先级，conflict > undecidable > duplicate-only >
multi_branch > single）
---------------------------------------------------------------
1. 证据缺失 -> undecidable：组内任一 claim 缺 ``point_drawing``
   （且无法用同弧同端 / 同弧同弧长位置的有点 claim 印证），或
   自环 CE（两侧连同一条全局弧），判无法区分，并列出
   ``missing_evidence``（缺哪条 CE、哪一侧、缺什么）。
   仅缺切线差（``bx_tangent_diff_deg`` /
   ``arc_tangent_diff_deg`` 为 None）不判 undecidable：切线是
   方向证据，不决定位置分组；缺失只记入 ``notes``，并在选
   canonical 时排在证据完整者之后。
2. 互斥竞争（满足任一即判）：
   (a) 弧端独占审计（全局）：同一 ``(global_arc, end)`` 的 claim
       落在 >=2 个不同 junction（代表点间距 > 容差）——同一物理
       端点不可能同时在两个位置（GPT §4 第二步用例 2：错误投影）。
       记入顶层 ``arc_end_conflicts``，相关 junction 标
       ``conflict_flags``。
   (b) 对侧分离（组内）：同一 junction 内，共享同一弧同一附着
       （同端点 / 同弧长位置）的 >=2 条 CE，其对侧附着点聚成
       >=2 簇（簇间距离 > 容差）——对侧明显分离，不是同一交汇。
   注意：同 junction 内多条 CE、且对侧附着也都落在同一 junction，
   是合法多分支，不是竞争（用例 1 / 用例 4）。
3. 重复观测：同一无序弧对、且两侧附着点逐侧在容差内（与生产
   ``_merge_continuation_edges`` 的「弧对 + 弧长位置」身份口径
   互为印证：两者结论不一致本身就是诊断信号），判同一 relation；
   canonical 取证据最完整、距离最小、CE id 最小者，其余为
   supporting。若组内全部 CE 都只是同一 relation 的重复，
   verdict 为 ``duplicate_observation``。
4. 合法多分支：组内不同全局弧数（去重后）>=3，且无上述竞争 /
   缺失，判 ``legal_multi_branch``。若组内既有重复 relation 又有
   其他不同弧的分支，仍判 ``legal_multi_branch``，重复关系列在
   ``relations`` 里（分支合法性是主判定，重复是子事实）。
   分裂 CE（两侧 claim 落在不同 junction）排除出度数 /
   ``relations`` 计数与 canonical 选择（冷读 A-🟡1，2026-12-10：
   否则分裂 CE 的单侧 claim 能把 2 弧 junction 撑成 3 弧、伪造
   合法多分支）；组内 CE 全部分裂时判 ``undecidable``。
5. 单条接续：组内只有一条 CE、两条不同弧，判
   ``single_connection``。

可复现性：全部排序用内容规范序（整图坐标 -> 弧 id -> CE id ->
侧别），与生产 ``content_sort_key`` 同口径；junction id 按代表点
规范序分配；canonical 选择 tie-break 到 CE id。输入顺序 / tile
顺序变化不改变任何输出（合成测试用例 6 覆盖）。

本模块不判断：弧归并是否正确、BX 观测是否正确、切线阈值是否
合理——那是 BX 观测层与标定集的事（设计文档 §7）。本模块只回答：
「给定这些 CE 声明，它们在位置上是不是同一物理交汇点、是什么
关系」。
"""

import json
import math

# 生产 CE 的输入字段（本模块只读这些字段；缺失字段按缺失证据处理，
# 不抛异常——fail-closed，见规则 1）。
CE_FIELDS = (
    "continuation_id", "global_arc_a", "global_arc_b",
    "attachment_a_global", "attachment_b_global",
    "dist_units", "bx_tangent_diff_deg", "arc_tangent_diff_deg",
    "bx_a", "bx_b", "tile_a", "tile_b", "kind",
)

DEFAULT_POS_TOL_UNITS = 2.0   # 整图坐标容差（图纸单位），见模块 docstring
DEFAULT_ARC_POS_TOL_PX = 16.0  # 同弧弧长位置容差（px），见模块 docstring


def _point(att):
    """附着点的整图坐标 [x, y]（图纸单位），缺失/非法返回 None。"""
    if not isinstance(att, dict):
        return None
    p = att.get("point_drawing")
    if (isinstance(p, (list, tuple)) and len(p) == 2
            and all(isinstance(v, (int, float))
                    and math.isfinite(v) for v in p)):
        return [float(p[0]), float(p[1])]
    return None


def _arc_pos(att):
    """弧长位置（px），缺失/非法返回 None。"""
    if not isinstance(att, dict):
        return None
    v = att.get("arc_length_pos_px")
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    return None


def _dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


def _claim_sort_key(claim):
    """claim 内容规范序：有点的按坐标，无点的排最后；再按弧、端、
    CE id、侧别。与输入顺序无关。"""
    p = claim["point"]
    return ((p[0], p[1]) if p is not None else (float("inf"), float("inf")),
            claim["global_arc_id"], claim["end"] or "",
            claim["continuation_id"], claim["side"])


def _collect_claims(ces):
    """CE 列表 -> claim 列表（每 CE 两侧各一 claim）。invalid 附着
    （valid is False）不建声明，但记入缺失证据，由调用方在
    undecidable 里呈现：此处只返回有效 claim 与 invalid 清单。"""
    claims = []
    invalid = []  # [(continuation_id, side, reason)]
    for ce in ces:
        cid = ce.get("continuation_id") or "?"
        for side in ("a", "b"):
            att = ce.get("attachment_%s_global" % side) or {}
            if att.get("valid") is False:
                invalid.append((cid, side,
                                att.get("fail_reason") or "附着映射无效"))
                continue
            claims.append({
                "continuation_id": cid,
                "side": side,
                "global_arc_id": ce.get("global_arc_" + side),
                "end": att.get("end"),
                "point": _point(att),
                "arc_length_pos_px": _arc_pos(att),
                "tile": ce.get("tile_" + side),
                "bx": ce.get("bx_" + side),
            })
    claims.sort(key=_claim_sort_key)
    return claims, invalid


def _same_junction_candidate(c1, c2, pos_tol_units, arc_pos_tol_px):
    """两 claim 能否属同一 junction（成对判断；聚类时要求与簇内
    全员都满足，即 complete-link）。"""
    p1, p2 = c1["point"], c2["point"]
    if p1 is None or p2 is None:
        return False
    if _dist(p1, p2) > pos_tol_units:
        return False
    # 同弧内部附着：弧长位置分离 > 容差时不得合并——弧折回时两段
    # 弧长相距很远的位置可能在整图坐标上几乎重合（合成测试用例 5b）。
    if (c1["global_arc_id"] == c2["global_arc_id"]
            and c1["end"] == "interior" and c2["end"] == "interior"):
        pos1, pos2 = c1["arc_length_pos_px"], c2["arc_length_pos_px"]
        if (pos1 is not None and pos2 is not None
                and abs(pos1 - pos2) > arc_pos_tol_px):
            return False
    return True


def _group_claims(claims, pos_tol_units, arc_pos_tol_px):
    """complete-link 聚类：新 claim 只有与簇内全员满足
    _same_junction_candidate 才入簇，否则新开簇。输入已按内容
    规范序排过，因此结果与输入顺序无关。

    同 CE 两侧优先同簇：一条 CE 的两个附着点本是同一次接续的两
    侧，理应在同一 junction；若先放的对侧 claim 已入某簇，优先
    试该簇（兼容才入，不兼容则新开簇，不许滑入另一簇）。没有这
    条，弧折回时会出现：GA1 弧长 100 与 400 的两点在图上几乎重
    合，GA3 端点（CE 对侧在 400 处）按点距会滑入 100 处的簇，
    把两个独立接入点错误合并（合成测试用例 5b）。
    返回簇列表（每簇为 claim 列表，按规范序排）。"""
    clusters = []
    placed_cluster_of_claim = {}  # id(claim) -> cluster index
    for claim in claims:
        # 对侧 claim 所在簇（若已放置）优先
        partner = None
        for other in claims:
            if (other is not claim
                    and other["continuation_id"]
                    == claim["continuation_id"]
                    and other["side"] != claim["side"]):
                partner = other
                break
        order = list(range(len(clusters)))
        if partner is not None and id(partner) in placed_cluster_of_claim:
            pref = placed_cluster_of_claim[id(partner)]
            order = [pref] + [i for i in order if i != pref]
        placed = None
        for idx in order:
            cluster = clusters[idx]
            if all(_same_junction_candidate(claim, m, pos_tol_units,
                                            arc_pos_tol_px)
                   for m in cluster):
                placed = cluster
                placed_cluster_of_claim[id(claim)] = idx
                break
        if placed is None:
            clusters.append([claim])
            placed_cluster_of_claim[id(claim)] = len(clusters) - 1
        else:
            placed.append(claim)
    return clusters


def _attach_pointless_claims(clusters, claims, pos_tol_units,
                             arc_pos_tol_px):
    """无点 claim 的归属：端点 claim 按同一 (弧, 端) 找有点簇；
    内部 claim 按同一弧且弧长位置在容差内找有点簇。找不到则自成
    一簇（point 为 None）。归属只是为了让报告能呈现它，不作为
    判定依据——带无点 claim 的组一律 undecidable（规则 1）。"""
    pointed = [c for c in claims if c["point"] is not None]
    pointless = [c for c in claims if c["point"] is None]
    if not pointless:
        return clusters, []
    # 簇 -> 其成员 claim（用于匹配）；无点簇不参与匹配
    inherited = []  # [(claim, junction_index_or_None)]
    for claim in pointless:
        target = None
        for idx, cluster in enumerate(clusters):
            members = [m for m in cluster if m["point"] is not None]
            if not members:
                continue
            if claim["end"] in ("a", "b"):
                if any(m["global_arc_id"] == claim["global_arc_id"]
                       and m["end"] == claim["end"] for m in members):
                    target = idx
                    break
            elif claim["end"] == "interior":
                if any(m["global_arc_id"] == claim["global_arc_id"]
                       and m["end"] == "interior"
                       and m["arc_length_pos_px"] is not None
                       and claim["arc_length_pos_px"] is not None
                       and abs(m["arc_length_pos_px"]
                               - claim["arc_length_pos_px"])
                       <= arc_pos_tol_px for m in members):
                    target = idx
                    break
        if target is None:
            clusters.append([claim])
            inherited.append((claim, len(clusters) - 1))
        else:
            clusters[target].append(claim)
            inherited.append((claim, target))
    return clusters, inherited


def _representative_point(cluster):
    """junction 代表点：成员有点 claim 的坐标均值（3 位小数）。
    无点簇返回 None。"""
    pts = [c["point"] for c in cluster if c["point"] is not None]
    if not pts:
        return None
    return [round(sum(p[0] for p in pts) / len(pts), 3),
            round(sum(p[1] for p in pts) / len(pts), 3)]


def _relation_key(ce, claims_by_ce_side):
    """relation 身份：无序弧对。重复判定还需两侧附着逐侧在容差内，
    由 _group_relations 做。"""
    return tuple(sorted([ce.get("global_arc_a"), ce.get("global_arc_b")]))


def _evidence_rank(ce):
    """canonical 选择排序键：切线证据缺失数 -> 距离 -> CE id。
    只供排序，不强选胜者（无真值时不淘汰其他候选）。"""
    missing = sum(1 for k in ("bx_tangent_diff_deg",
                              "arc_tangent_diff_deg")
                  if ce.get(k) is None)
    dist = ce.get("dist_units")
    dist = dist if isinstance(dist, (int, float)) else float("inf")
    return (missing, dist, ce.get("continuation_id") or "")


def _group_relations(ces_in_group, claims_by_ce_side, pos_tol_units):
    """组内 CE 按 relation 分组：同一无序弧对、且两侧附着点逐侧在
    容差内（两侧按弧 id 对齐），判同一物理接续的重复观测。
    返回 [{relation_key, continuation_ids, canonical_id,
    supporting_ids}]（按 relation_key 与 canonical_id 规范序）。"""
    groups = []  # [(key, rep_points, [ce])]
    for ce in sorted(ces_in_group, key=_evidence_rank):
        key = _relation_key(ce, claims_by_ce_side)
        pts = []
        for side in ("a", "b"):
            claim = claims_by_ce_side.get(
                (ce.get("continuation_id"), side))
            pts.append(claim["point"] if claim else None)
        # 按弧 id 对齐两侧点：(弧, 点) 排序后比较
        aligned = tuple(sorted(
            [(ce.get("global_arc_" + s), pts[i])
             for i, s in enumerate(("a", "b"))]))
        placed = None
        for g in groups:
            gkey, grep, members = g
            if gkey != key:
                continue
            ok = True
            for (gid1, p1), (gid2, p2) in zip(aligned, grep):
                if gid1 != gid2 or p1 is None or p2 is None \
                        or _dist(p1, p2) > pos_tol_units:
                    ok = False
                    break
            if ok:
                placed = g
                break
        if placed is None:
            groups.append((key, aligned, [ce]))
        else:
            placed[2].append(ce)
    out = []
    for key, _rep, members in groups:
        members.sort(key=_evidence_rank)
        out.append({
            "relation_key": "|".join(str(g) for g in key),
            "continuation_ids": [m.get("continuation_id")
                                 for m in members],
            "canonical_id": members[0].get("continuation_id"),
            "supporting_ids": [m.get("continuation_id")
                               for m in members[1:]],
        })
    out.sort(key=lambda r: (r["relation_key"], r["canonical_id"]))
    return out


def _far_side_clusters(ces_sharing, claims_by_ce_side, this_junction_idx,
                       junction_of_claim, pos_tol_units):
    """对侧分离检查（规则 2b）：共享同一弧同一附着的若干 CE，各自
    对侧 claim 所在的 junction 下标集合。若对侧落在 >=2 个不同
    junction，判对侧分离。返回 (separated: bool, far_junction_ids)。
    对侧 claim 缺失（无点 / invalid）时不参与——缺证据走规则 1，
    不在此处判竞争。"""
    far = set()
    for ce, this_side in ces_sharing:
        other_side = "b" if this_side == "a" else "a"
        claim = claims_by_ce_side.get(
            (ce.get("continuation_id"), other_side))
        if claim is None or claim["point"] is None:
            continue
        far.add(junction_of_claim[id(claim)])
    return len(far) >= 2, sorted(far)


def analyze_junctions(ces, pos_tol_units=DEFAULT_POS_TOL_UNITS,
                      arc_pos_tol_px=DEFAULT_ARC_POS_TOL_PX):
    """主入口（纯函数）：输入 CE 列表，输出 junction 分组与关系判定。

    返回 dict：{"junctions": [...], "arc_end_conflicts": [...],
    "split_continuations": [...], "summary": {...}}。不修改输入
    （内部只读）；不做 IO。
    """
    ces = list(ces or [])
    ce_by_id = {}
    for ce in ces:
        cid = ce.get("continuation_id")
        if cid is not None:
            ce_by_id[cid] = ce
    claims, invalid = _collect_claims(ces)
    clusters = _group_claims(
        [c for c in claims if c["point"] is not None],
        pos_tol_units, arc_pos_tol_px)
    clusters, _inherited = _attach_pointless_claims(
        clusters, claims, pos_tol_units, arc_pos_tol_px)

    # junction id 按代表点规范序分配（无点簇排最后，按首 claim 序）。
    def _junction_order_key(cluster):
        rep = _representative_point(cluster)
        first = cluster[0]
        return ((rep[0], rep[1]) if rep is not None
                else (float("inf"), float("inf")),
                first["continuation_id"], first["side"])

    clusters.sort(key=_junction_order_key)
    junction_of_claim = {}
    junctions = []
    for idx, cluster in enumerate(clusters):
        jid = "JH%03d" % (idx + 1)
        for claim in cluster:
            junction_of_claim[id(claim)] = idx
        junctions.append({"junction_id": jid, "cluster": cluster,
                          "point": _representative_point(cluster)})

    claims_by_ce_side = {}
    for claim in claims:
        claims_by_ce_side[(claim["continuation_id"],
                           claim["side"])] = claim

    # ---- 规则 2a：弧端独占审计（全局）----
    arc_end_to_junctions = {}
    for idx, j in enumerate(junctions):
        for claim in j["cluster"]:
            if claim["end"] in ("a", "b"):
                arc_end_to_junctions.setdefault(
                    (claim["global_arc_id"], claim["end"]),
                    {}).setdefault(idx, set()).add(
                        claim["continuation_id"])
    arc_end_conflicts = []
    conflicted_ce_ids = set()
    for (gid, end) in sorted(arc_end_to_junctions):
        jmap = arc_end_to_junctions[(gid, end)]
        if len(jmap) < 2:
            continue
        jids = sorted(jmap)
        ce_ids = sorted({cid for s in jmap.values() for cid in s})
        # 代表点间距（无点 junction 不参与距离计算，仍列入冲突）
        pts = [junctions[i]["point"] for i in jids
               if junctions[i]["point"] is not None]
        sep = None
        if len(pts) >= 2:
            sep = round(max(_dist(pts[i], pts[j])
                            for i in range(len(pts))
                            for j in range(i + 1, len(pts))), 3)
        if sep is None:
            sep_txt = "未知（有无点 junction 参与），仍按不同物理位置计冲突"
        else:
            sep_txt = "%s 单位 > 容差 %s 单位" % (sep, pos_tol_units)
        arc_end_conflicts.append({
            "global_arc_id": gid, "end": end,
            "junction_ids": ["JH%03d" % (i + 1) for i in jids],
            "continuation_ids": ce_ids,
            "separation_units": sep,
            "reason": "同一弧端 %s/%s 被 %d 条 CE 附着在 %d 个不同"
                      "物理位置（代表点间距 %s）"
                      % (gid, end, len(ce_ids), len(jids), sep_txt),
        })
        conflicted_ce_ids.update(ce_ids)

    # ---- CE 两侧分裂审计（先算：verdict 计算须排除分裂 CE）----
    # 一条 CE 的两侧 claim 落在不同 junction，说明该 CE 自身几何不
    # 一致（两侧附着点相距 > 容差，或被弧长否决隔开）。分裂 CE 的
    # 单侧 claim 不得计入度数 / relations（否则能把 2 弧 junction
    # 撑成 3 弧、伪造 legal_multi_branch，冷读 A-🟡1，2026-12-10），
    # 也不得当 canonical；只留在 claims 与 notes 里备查。组内 CE
    # 全部分裂时该组无可用接续证据，判 undecidable。
    ce_junctions = {}
    for idx, j in enumerate(junctions):
        for c in j["cluster"]:
            ce_junctions.setdefault(c["continuation_id"], set()).add(idx)
    split_continuations = sorted(
        cid for cid, js in ce_junctions.items() if len(js) >= 2)
    split_set = set(split_continuations)

    # ---- 逐组判定 ----
    invalid_by_ce = {}
    for cid, side, reason in invalid:
        invalid_by_ce.setdefault(cid, []).append(
            "%s 侧附着无效：%s" % (side, reason))

    for idx, j in enumerate(junctions):
        cluster = j["cluster"]
        ce_ids = sorted({c["continuation_id"] for c in cluster})
        # 分裂 CE 排除出度数 / relations 计数与 canonical 选择（A-🟡1）：
        # ce_ids（组内全部 CE）仍保留在输出里备查，claims 亦然。
        split_here = sorted(set(ce_ids) & split_set)
        counted_ce_ids = [cid for cid in ce_ids if cid not in split_set]
        ces_in_group = [ce_by_id[cid] for cid in counted_ce_ids
                        if cid in ce_by_id]
        arcs = sorted({c["global_arc_id"] for c in cluster
                       if c["global_arc_id"] is not None
                       and c["continuation_id"] not in split_set})
        relations = _group_relations(ces_in_group, claims_by_ce_side,
                                     pos_tol_units)
        missing = []
        notes = []
        for c in cluster:
            if c["point"] is None:
                missing.append(
                    "CE %s %s 侧缺附着点 point_drawing（弧 %s，端 %s）"
                    % (c["continuation_id"], c["side"],
                       c["global_arc_id"], c["end"]))
        for cid in ce_ids:
            missing.extend(invalid_by_ce.get(cid, []))
        # 自环：同一 CE 两侧连同一条全局弧（global_arc_a ==
        # global_arc_b），即弧自己接自己。注意：正常 CE 的两侧
        # claim 本来就应落在同一 junction，那不是自环。
        self_loop = [cid for cid in ce_ids
                     if cid in ce_by_id
                     and ce_by_id[cid].get("global_arc_a") is not None
                     and ce_by_id[cid].get("global_arc_a")
                     == ce_by_id[cid].get("global_arc_b")]
        if self_loop:
            missing.append("自环 CE 需人工核对：%s 两侧连同一条弧"
                           % ", ".join(sorted(self_loop)))
        for ce in ces_in_group:
            if ce.get("bx_tangent_diff_deg") is None \
                    or ce.get("arc_tangent_diff_deg") is None:
                notes.append("CE %s 切线证据缺失（方向证据不全，"
                             "不影响位置分组）"
                             % ce.get("continuation_id"))
        conflict_flags = []
        if ce_ids and set(ce_ids) & conflicted_ce_ids:
            for conf in arc_end_conflicts:
                if (j["junction_id"] in conf["junction_ids"]
                        and set(ce_ids) & set(conf["continuation_ids"])):
                    conflict_flags.append(
                        "弧端独占冲突：弧 %s 端 %s 亦附着于 %s"
                        % (conf["global_arc_id"], conf["end"],
                           [x for x in conf["junction_ids"]
                            if x != j["junction_id"]]))
        # 规则 2b：组内对侧分离——按「同一弧同一附着」分组共享 CE。
        # 同一簇内位置已在容差内，故共享键只用 (弧, 端)，不另按弧长
        # 位置细分（400 与 405px 的同弧内部附着属同一附着）。
        sharing_groups = {}
        for c in cluster:
            if c["point"] is None:
                continue
            key = (c["global_arc_id"], c["end"])
            sharing_groups.setdefault(key, []).append(
                (ce_by_id.get(c["continuation_id"]), c["side"]))
        far_separated = False
        for key, members in sharing_groups.items():
            distinct = {(id(ce), side) for ce, side in members
                        if ce is not None}
            ces_sharing = [(ce, side) for ce, side in members
                           if ce is not None]
            if len({ce.get("continuation_id")
                    for ce, _ in ces_sharing}) < 2:
                continue
            separated, far_jids = _far_side_clusters(
                ces_sharing, claims_by_ce_side, idx,
                junction_of_claim, pos_tol_units)
            if separated:
                far_separated = True
                conflict_flags.append(
                    "对侧分离：弧 %s（%s）同一附着的 %d 条 CE 对侧"
                    "落在不同交汇点 %s"
                    % (key[0], key[1] or "interior",
                       len({ce.get("continuation_id")
                            for ce, _ in ces_sharing}),
                       ["JH%03d" % (i + 1) for i in far_jids]))
        # ---- verdict（优先级：conflict > undecidable >
        #      duplicate-only > multi_branch > single）----
        if conflict_flags:
            verdict = "mutual_conflict"
            reason = "；".join(conflict_flags)
        elif missing:
            verdict = "undecidable"
            reason = "证据缺失，无法区分：%s" % "；".join(missing)
        elif not ces_in_group:
            # 组内 CE 全部分裂：无一条可用接续能计入判定。
            verdict = "undecidable"
            reason = ("组内 CE 全部两侧分裂（%s），无可用接续证据，"
                      "拒识待人工" % ", ".join(split_here))
            missing.append("组内 CE 全部两侧分裂：%s"
                           % ", ".join(split_here))
        elif (len(relations) == 1
                and len(relations[0]["continuation_ids"]) >= 2):
            verdict = "duplicate_observation"
            reason = ("同一物理接续重复观测：关系 %s 由 %d 条 CE 报告，"
                      "canonical 为 %s，其余为 supporting"
                      % (relations[0]["relation_key"],
                         len(relations[0]["continuation_ids"]),
                         relations[0]["canonical_id"]))
        elif len(arcs) >= 3:
            verdict = "legal_multi_branch"
            reason = ("同一物理交汇点连 %d 条不同弧（度数 %d），"
                      "对侧附着均落在同一交汇点，属合法多分支"
                      % (len(arcs), len(arcs)))
            if split_here:
                # 计入判定的 CE 对侧确在同点；分裂 CE 已排除，须明说，
                # 否则 reason 与 notes 自相矛盾（A-🟡1）。
                reason += "；分裂 CE（%s）已排除出度数/关系计数" % (
                    ", ".join(split_here))
            if len(relations) != len(ces_in_group):
                reason += "；其中 %d 条 CE 为重复观测（见 relations）" % (
                    len(ces_in_group) - len(relations))
        elif len(ces_in_group) == 1 and len(arcs) == 2:
            verdict = "single_connection"
            reason = "单条 CE 连接两条弧，无竞争、无重复、无缺失"
        elif len(ces_in_group) == 0:
            verdict = "undecidable"
            reason = "组内无有效 CE"
            missing.append("组内无有效 CE")
        else:
            verdict = "undecidable"
            reason = "未覆盖的组形态（弧 %s，CE %s），拒识待人工" % (
                arcs, ce_ids)
            missing.append("未覆盖的组形态，需人工核对")
        j.update({
            "point_drawing": j.pop("point"),
            "claims": [{
                "continuation_id": c["continuation_id"],
                "side": c["side"],
                "global_arc_id": c["global_arc_id"],
                "end": c["end"],
                "point_drawing": c["point"],
                "arc_length_pos_px": c["arc_length_pos_px"],
                "tile": c["tile"], "bx": c["bx"],
            } for c in sorted(cluster, key=_claim_sort_key)],
            "arcs": arcs,
            "degree": len(arcs),
            "continuation_ids": ce_ids,
            "excluded_split_continuation_ids": split_here,
            "relations": relations,
            "verdict": verdict,
            "reason": reason,
            "missing_evidence": missing,
            "conflict_flags": conflict_flags,
            "notes": sorted(set(notes)),
        })
        del j["cluster"]

    summary = {
        "n_junctions": len(junctions),
        "n_single_connection": sum(
            1 for j in junctions if j["verdict"] == "single_connection"),
        "n_legal_multi_branch": sum(
            1 for j in junctions if j["verdict"] == "legal_multi_branch"),
        "n_duplicate_observation": sum(
            1 for j in junctions if j["verdict"] == "duplicate_observation"),
        "n_mutual_conflict": sum(
            1 for j in junctions if j["verdict"] == "mutual_conflict"),
        "n_undecidable": sum(
            1 for j in junctions if j["verdict"] == "undecidable"),
        "n_arc_end_conflicts": len(arc_end_conflicts),
        "pos_tol_units": pos_tol_units,
        "arc_pos_tol_px": arc_pos_tol_px,
    }
    # CE 两侧分裂审计（判定前已算出 split_continuations 并排除出
    # verdict；此处只把提示写进各组 notes。见 A-🟡1 修法，2026-12-10）。
    for j in junctions:
        split_here = sorted(
            cid for cid in j["continuation_ids"]
            if cid in split_continuations)
        if split_here:
            j["notes"] = sorted(set(j["notes"]) | {
                "CE 两侧分裂在不同交汇点，需人工核对：%s"
                % ", ".join(split_here)})
    summary["n_split_continuations"] = len(split_continuations)
    return {"junctions": junctions,
            "arc_end_conflicts": arc_end_conflicts,
            "split_continuations": split_continuations,
            "summary": summary}


def analyze_junctions_json(ces, pos_tol_units=DEFAULT_POS_TOL_UNITS,
                           arc_pos_tol_px=DEFAULT_ARC_POS_TOL_PX):
    """analyze_junctions 的 JSON 序列化版（键排序，便于比对）。"""
    return json.dumps(analyze_junctions(ces, pos_tol_units,
                                        arc_pos_tol_px),
                      ensure_ascii=False, sort_keys=True)
