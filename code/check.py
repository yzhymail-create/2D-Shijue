# -*- coding: utf-8 -*-
"""拓扑校验与拒识分流（需求R4~R8/R19/R20/R24）。

校验只报告不改数据：不过项进清单，相关记录状态保持待确认。
"""


def check_entities(entities):
    """执行R4~R8/R19/R20检查。返回 checks dict（每项含pass与明细）。"""
    nodes = entities["nodes"]
    segs = entities["segments"]
    by_id = {n["machine_id"]: n for n in nodes}
    # R4 每段两端必有节点
    r4_bad = [s["seg_id"] for s in segs if s["n_end_nodes"] != 2]
    # R5 分支点度数>=3（Q5已定2026-12-05：带N编号度数2是分段点、
    # IPS/卡扣分段点度数2，均不报失败，单列保留清单）
    r5_retained = [n["machine_id"] + "(" + n["drawing_label"] + ",deg=" + str(n["degree"]) + ")"
                   for n in nodes if n["degree"] == 2
                   and (n["type"] == "分段点"
                        or (n["type"] == "分支点"
                            and n["drawing_label"].startswith("N")))]
    r5_bad = [n["machine_id"] + "(" + n["drawing_label"] + ",deg=" + str(n["degree"]) + ")"
              for n in nodes if n["type"] == "分支点" and n["degree"] < 3
              and not (n["degree"] == 2
                       and n["drawing_label"].startswith("N"))]
    # R6 无自环
    r6_bad = [s["seg_id"] for s in segs
              if len(s["end_nodes"]) == 2 and s["end_nodes"][0] == s["end_nodes"][1]]
    # R7 长度来源齐全
    r7_bad = [s["seg_id"] for s in segs if not s["length_source"]]
    # R8 编号不重复（已识别编号）
    seen, dup = {}, []
    for n in nodes:
        lab = n["drawing_label"]
        if lab == "未识别":
            continue
        if lab in seen:
            dup.append(lab)
        seen[lab] = n["machine_id"]
    # R19 悬空端/重复边/孤立子图
    dangling = [n["machine_id"] for n in nodes if n["degree"] == 1 and n["type"] == "待确认"]
    pair_seen, dup_edges = {}, []
    for s in segs:
        if len(s["end_nodes"]) == 2:
            p = tuple(sorted(s["end_nodes"]))
            if p in pair_seen:
                dup_edges.append(s["seg_id"])
            pair_seen[p] = s["seg_id"]
    # 孤立子图：并查集分量
    parent = {n["machine_id"]: n["machine_id"] for n in nodes}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for s in segs:
        if len(s["end_nodes"]) == 2:
            ra, rb = find(s["end_nodes"][0]), find(s["end_nodes"][1])
            if ra != rb:
                parent[ra] = rb
    comps = {}
    for nid in parent:
        comps.setdefault(find(nid), []).append(nid)
    # R20 无符号分支（待确认交叉清单）；第二轮节点带kind字段，首跑靠key前缀
    r20 = [n["machine_id"] for n in nodes
           if (n.get("kind") == "J" or n["key"].startswith("('J'"))
           and n["drawing_label"] == "未识别"]
    return {
        "R4_two_ends": {"pass": len(r4_bad) == 0, "bad": r4_bad},
        "R5_branch_degree": {"pass": len(r5_bad) == 0, "bad": r5_bad,
                             "degree2_retained_q5": r5_retained},
        "R6_no_self_loop": {"pass": len(r6_bad) == 0, "bad": r6_bad},
        "R7_length_source": {"pass": len(r7_bad) == 0, "bad": r7_bad},
        "R8_label_unique": {"pass": len(dup) == 0, "duplicates": dup},
        "R19_dangling_ends": {"count": len(dangling), "nodes": dangling},
        "R19_duplicate_edges": {"count": len(dup_edges), "segs": dup_edges},
        "R19_components": {"count": len(comps),
                           "sizes": sorted((len(v) for v in comps.values()), reverse=True)},
        "R20_unlabeled_junctions": {"count": len(r20), "nodes": r20},
        "node_degrees": {n["machine_id"]: n["degree"] for n in nodes},
    }
