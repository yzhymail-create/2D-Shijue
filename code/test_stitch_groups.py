# -*- coding: utf-8 -*-
"""stitch_pilot 成组规范序与交点度数一致性测试（自家审查 R55 Y-1/Y-2）。

覆盖：
- S1 三角关系全排列：A-B、B-C compatible 但 A-C 不 compatible，
  输入任意排列下分组（按 observation_id 集合）一致，A/C 不同组
  （Y-1：成组前内容规范序，分组与输入排列无关）；
- S2 较大随机集多轮打乱：12 个节点观测 50 轮打乱分组一致；
- S3 弧观测规范序：弧按 bbox+排序端点+弧长排序，点列反向的
  同一弧 key（除 observation_id tiebreak 外）相同；打乱后分组一致；
- S4 交点 degree 一致性（Y-2）：距离达标时 degree 差 0/1
  compatible、差 2 拒；距离超限拒；fail_reasons 逐项。
运行：python3 code/test_stitch_groups.py
（本地依赖目录缺省取项目上级 .pylibs，可用环境变量
HARNESS_LOCAL_LIBS 指定；Windows 按 requirements.txt 安装。）
"""
import itertools
import os
import random
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import config
import stitch_pilot as sp

FAIL = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name +
          ("" if cond else "  " + detail))
    if not cond:
        FAIL.append(name)


def node(oid, tile, x, y):
    return {"observation_id": oid, "tile": tile, "drawing": [x, y]}


def junc(oid, tile, x, y, degree):
    return {"observation_id": oid, "tile": tile, "drawing": [x, y],
            "degree": degree}


def arc(oid, tile, pts, length=100):
    return {"observation_id": oid, "tile": tile,
            "points_drawing": pts, "length_px": length,
            "bbox_drawing": [min(p[0] for p in pts),
                             min(p[1] for p in pts),
                             max(p[0] for p in pts),
                             max(p[1] for p in pts)]}


def partition(groups, items):
    return frozenset(
        frozenset(items[i]["observation_id"] for i in g)
        for g in groups)


def make_compat(items, tol):
    def compat(i, j):
        if items[i]["tile"] == items[j]["tile"]:
            return False
        return sp.dist(items[i]["drawing"], items[j]["drawing"]) <= tol
    return compat


# ---- S1 三角全排列（节点，tol=25）----
base = [node("r:t1:A", "t1", 0, 0), node("r:t2:B", "t2", 20, 0),
        node("r:t3:C", "t3", 40, 0)]
ref_groups, _ = sp.constrained_groups(base, make_compat(base, 25.0))
ref = partition(ref_groups, base)
bad = []
for p in itertools.permutations(base):
    p = list(p)
    g, _ = sp.constrained_groups(p, make_compat(p, 25.0))
    if partition(g, p) != ref:
        bad.append([x["observation_id"] for x in p])
check("S1 三角全排列分组一致", not bad, "不一致排列=%s" % bad)
check("S1 A与C不同组",
      all(not ({"r:t1:A", "r:t3:C"} <= set(s)) for s in ref),
      str([sorted(s) for s in ref]))
check("S1 无组含三者", all(len(s) < 3 for s in ref))

# ---- S2 12 观测 50 轮打乱 ----
rng = random.Random(20261205)
big = []
for k in range(4):
    cx, cy = 200 * k, 100 * k
    for j in range(3):
        big.append(node("r:t%d:N%d_%d" % (j + 1, k, j),
                        "t%d" % (j + 1), cx + 8 * j, cy + 3 * j))
ref = partition(sp.constrained_groups(big, make_compat(big, 25.0))[0],
                big)
bad = 0
for _ in range(50):
    shuffled = list(big)
    rng.shuffle(shuffled)
    g, _ = sp.constrained_groups(shuffled, make_compat(shuffled, 25.0))
    if partition(g, shuffled) != ref:
        bad += 1
check("S2 12观测50轮打乱分组一致", bad == 0, "不一致=%d/50" % bad)

# ---- S3 弧规范序：反向点列 key 相同（除 oid）+ 打乱分组一致 ----
a1 = arc("r:t1:ARC001", "t1", [[0, 0], [5, 1], [10, 2]])
a1r = arc("r:t1:ARC001", "t1", [[10, 2], [5, 1], [0, 0]])
check("S3 弧反向点列规范序key相同",
      sp.content_sort_key(a1) == sp.content_sort_key(a1r),
      "%s vs %s" % (sp.content_sort_key(a1),
                    sp.content_sort_key(a1r)))
arcs = [arc("r:t1:ARC001", "t1", [[0, 0], [10, 2]]),
        arc("r:t2:ARC002", "t2", [[1, 0], [11, 2]]),
        arc("r:t3:ARC003", "t3", [[100, 0], [110, 2]]),
        arc("r:t4:ARC004", "t4", [[101, 0], [111, 2]])]


def arc_compat(items):
    def compat(i, j):
        if items[i]["tile"] == items[j]["tile"]:
            return False
        return sp.dist(items[i]["points_drawing"][0],
                       items[j]["points_drawing"][0]) <= 25.0
    return compat


ref = partition(sp.constrained_groups(arcs, arc_compat(arcs))[0], arcs)
bad = 0
for _ in range(30):
    shuffled = list(arcs)
    rng.shuffle(shuffled)
    g, _ = sp.constrained_groups(shuffled, arc_compat(shuffled))
    if partition(g, shuffled) != ref:
        bad += 1
check("S3 弧观测30轮打乱分组一致", bad == 0, "不一致=%d/30" % bad)

# ---- S4 交点 degree 一致性（Y-2）----
tol = config.STITCH_JUNCTION_TOL_UNITS
dmax = config.STITCH_JUNCTION_DEGREE_DIFF_MAX
check("S4 参数进config（差上限=1）", dmax == 1, "=%s" % dmax)
ev = sp.junction_pair_evidence(junc("r:t1:J001", "t1", 0, 0, 1),
                               junc("r:t2:J001", "t2", 1, 0, 1))
check("S4 degree相等compatible", ev["compatible"] and not ev["fail_reasons"],
      str(ev))
ev = sp.junction_pair_evidence(junc("r:t1:J001", "t1", 0, 0, 1),
                               junc("r:t2:J001", "t2", 1, 0, 2))
check("S4 degree差1compatible", ev["compatible"] and ev["degree_diff"] == 1,
      str(ev))
ev = sp.junction_pair_evidence(junc("r:t1:J001", "t1", 0, 0, 1),
                               junc("r:t2:J001", "t2", 1, 0, 3))
check("S4 degree差2拒",
      not ev["compatible"]
      and any("degree" in r for r in ev["fail_reasons"]), str(ev))
ev = sp.junction_pair_evidence(junc("r:t1:J001", "t1", 0, 0, 2),
                               junc("r:t2:J001", "t2", tol + 1, 0, 2))
check("S4 距离超限拒",
      not ev["compatible"]
      and any("距离" in r for r in ev["fail_reasons"]), str(ev))
# degree 拒的交点对不得同组（经 constrained_groups 全链）
js = [junc("r:t1:J001", "t1", 0, 0, 1),
      junc("r:t2:J001", "t2", 1, 0, 3),
      junc("r:t3:J001", "t3", 1, 1, 2)]


def jcompat(items):
    def compat(i, j):
        if items[i]["tile"] == items[j]["tile"]:
            return False
        return sp.junction_pair_evidence(items[i], items[j])["compatible"]
    return compat


g, _ = sp.constrained_groups(js, jcompat(js))
part = partition(g, js)
check("S4 degree差2的J001(t1)与J001(t2)不同组",
      all(not ({"r:t1:J001", "r:t2:J001"} <= set(s)) for s in part),
      str([sorted(s) for s in part]))

print()
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS")
