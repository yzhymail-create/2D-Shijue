# -*- coding: utf-8 -*-
"""受约束完全连接成组共用函数（名称只在一处定义）。

compare_offset_pilot.candidate_groups 与 stitch_pilot.constrained_groups
共用：按给定顺序逐个安置，新成员须与组内所有成员两两 compatible
（完全连接约束）才入组，否则另起一组；不用 DSU 传递合并
（GPT 候选组传递性复审 P0-1）。

安置顺序由调用方按内容规范序给出（整图坐标→tile→id，与输入排列、
id 命名无关），使分组结果与输入顺序无关（GPT 完整方案复审 P0-3；
自家审查 R55 Y-1 要求拼接原型同口径，2026-12-05）。
"""


def complete_link_groups(order, compatible):
    """完全连接 first-fit 成组。

    order: 观测下标的安置顺序（调用方给内容规范序）；
    compatible(i, j) -> bool：无序对是否可归并。
    返回 (groups, group_of)：groups 为下标列表的列表（组序按首
    成员在 order 中出现序，组内成员按 order 序），group_of 为
    下标 -> 组号。"""
    groups, group_of = [], {}
    for i in order:
        placed = None
        for gi, members in enumerate(groups):
            if all(compatible(i, m) for m in members):
                placed = gi
                break
        if placed is None:
            groups.append([i])
            group_of[i] = len(groups) - 1
        else:
            groups[placed].append(i)
            group_of[i] = placed
    return groups, group_of
