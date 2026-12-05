# -*- coding: utf-8 -*-
"""compare_offset_pilot v3 受约束成组反例测试（GPT 候选组传递性复审）。

覆盖：
- T1 A-B-C 链式传递：A-B、B-C 两两相容但 A-C 超容差，
  三者不得无条件归同一组（P0-1）；
- T2 同 tile 环形间接合并：A1-B1-C1-A2 环，A1/A2 同 tile，
  不得被间接合并进同一组（P0-2）；
- T3 近邻平行对象：中心距离在容差内但尺寸/状态/半径不一致，
  只记候选边、不归并（P0-3）；
- T4 膨胀核由容差推导：核边长=2*容差+1，膨胀覆盖半径=容差
  （P1-6）；
- T5 区状态结构化推导（P1-5）。
- T6 排列不变性（GPT 完整方案复审 P0-3）：输入顺序随机打乱、
  obs_id 改名后分组等价一致；划分不唯一的组标
  ambiguous_partition。
运行：python3 code/test_compare_groups.py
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

import cv2
import numpy as np

import compare_offset_pilot as cp

FAIL = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name +
          ("" if cond else "  " + detail))
    if not cond:
        FAIL.append(name)


def node(obs_id, tile, x, y, r=15, cov=0.5):
    return {"obs_id": obs_id, "tile": tile, "x": x, "y": y,
            "r_px": r, "coverage": cov, "zone_id": None,
            "run_id": "test"}


def zone(obs_id, tile, x, y, w=148, h=96, state="reconnected",
         stubs=2):
    return {"obs_id": obs_id, "tile": tile, "zone_id": obs_id,
            "x": x, "y": y, "bbox_px": [0, 0, w, h],
            "status_structured": {
                "continuation_state": state, "stub_count": stubs,
                "pending_stub_count": 0, "pending_reason": None,
                "pending_reasons_raw": [],
                "connectivity_evidence": "pairs_drawn:1",
                "status_text": "test"},
            "run_id": "test"}


def group_of(groups, obs_id):
    for g in groups:
        if obs_id in g["members"]:
            return g
    return None


# ---- T1 A-B-C 链式传递（节点，tol=25）----
obs = [node("t1/A", "t1", 0, 0), node("t2/B", "t2", 20, 0),
       node("t3/C", "t3", 40, 0)]
_, edges, groups, conf = cp.candidate_groups(obs, 25.0, "node")
ga, gc = group_of(groups, "t1/A"), group_of(groups, "t3/C")
check("T1 A与C不同组", ga is not gc,
      "A组=%s C组=%s" % (ga["members"], gc["members"]))
check("T1 无组含三者", all(len(g["members"]) < 3 for g in groups))
check("T1 链式冲突已记录", len(conf) >= 1,
      "conflicts=%s" % conf)
for g in groups:
    md = g["pairwise_dist_units"]["max"]
    check("T1 组内最大两两距离<=容差 (%s)" % g["global_candidate_id"],
          md is None or md <= 25.0, "max=%s" % md)

# ---- T2 同 tile 环形间接合并（节点，tol=25）----
obs = [node("t1/A1", "t1", 0, 0), node("t2/B1", "t2", 12, 0),
       node("t3/C1", "t3", 24, 0), node("t1/A2", "t1", 36, 0)]
_, edges, groups, conf = cp.candidate_groups(obs, 25.0, "node")
g1, g2 = group_of(groups, "t1/A1"), group_of(groups, "t1/A2")
check("T2 A1与A2不同组", g1 is not g2,
      "A1组=%s A2组=%s" % (g1["members"], g2["members"]))
check("T2 无组同tile成员>1",
      all(all(c <= 1 for c in g["per_tile_member_counts"].values())
          for g in groups),
      str([g["per_tile_member_counts"] for g in groups]))
check("T2 含同tile重复的组不得probable",
      all(g["final_status"] != "probable_match"
          for g in groups
          if any(c > 1 for c in g["per_tile_member_counts"].values())))

# ---- T3 近邻平行对象不误并（区：状态/尺寸；节点：半径）----
obs = [zone("t1/Z1", "t1", 0, 0, state="reconnected", stubs=2),
       zone("t2/Z2", "t2", 5, 0, state="blocked", stubs=1),
       zone("t3/Z3", "t3", 6, 0, w=60, h=30,
            state="reconnected", stubs=2)]
_, edges, groups, conf = cp.candidate_groups(obs, 30.0, "zone")
check("T3 三区各成一组", len(groups) == 3,
      str([g["members"] for g in groups]))
check("T3 候选边存在但compatible=False",
      len(edges) == 3 and all(not e["compatible"] for e in edges),
      str(edges))
check("T3 冲突原因含状态或尺寸",
      all(any(k in c["reason"] for k in ("状态", "stub", "宽差", "高差"))
          for c in conf), str(conf))
obs = [node("t1/N1", "t1", 0, 0, r=12), node("t2/N2", "t2", 3, 0, r=20)]
_, edges, groups, conf = cp.candidate_groups(obs, 25.0, "node")
check("T3 半径差过大不归并", len(groups) == 2 and
      edges and not edges[0]["compatible"], str(edges))

# ---- T4 膨胀核由容差推导 ----
for tol in (1, 2, 3, 5):
    k = cp.skel_tol_kernel(tol)
    check("T4 容差%d核边长=%d" % (tol, 2 * tol + 1),
          k.shape == (2 * tol + 1, 2 * tol + 1), str(k.shape))
    img = np.zeros((41, 41), np.uint8)
    img[20, 20] = 1
    d = cv2.dilate(img, k)
    check("T4 容差%d水平覆盖恰为%dpx" % (tol, tol),
          d[20, 20 + tol] == 1 and d[20, 20 + tol + 1] == 0)

# ---- T5 区状态结构化推导 ----
z = {"status": "已接续", "pairs_drawn": [{}], "path_stubs": ["a", "b"],
     "pending_stubs": [], "pending": []}
s = cp.zone_status_structured(z)
check("T5 reconnected", s["continuation_state"] == "reconnected"
      and s["stub_count"] == 2 and s["pending_reason"] is None, str(s))
z = {"status": "未切断无需接续（路径经眼圈环骨架在区外连通）",
     "pairs_drawn": [], "path_stubs": [], "pending_stubs": [],
     "pending": []}
s = cp.zone_status_structured(z)
check("T5 uncut", s["continuation_state"] == "uncut", str(s))
z = {"status": "阻断待确认（单侧路径桩）", "pairs_drawn": [],
     "path_stubs": ["a"], "pending_stubs": [],
     "pending": [{"reason": "单侧路径桩，区内/图内无对应桩"}]}
s = cp.zone_status_structured(z)
check("T5 blocked单侧桩", s["continuation_state"] == "blocked"
      and s["pending_reason"] == "single_side_stub", str(s))
z = {"status": "阻断待确认（无路径桩且连通性未证）", "pairs_drawn": [],
     "path_stubs": [], "pending_stubs": [], "pending": []}
s = cp.zone_status_structured(z)
check("T5 blocked无桩", s["pending_reason"]
      == "no_path_stub_connectivity_unproven", str(s))
z = {"status": "阻断待确认（配对未达标）", "pairs_drawn": [],
     "path_stubs": ["a", "b"], "pending_stubs": [],
     "pending": [{"reason": "无同路且方向/共线达标的配对（弧ID硬约束）"}]}
s = cp.zone_status_structured(z)
check("T5 blocked配对未达标", s["pending_reason"]
      == "pairing_below_threshold", str(s))
# 关键回归：两种 blocked 文案前缀相同但结构化字段不同
z1 = cp.zone_status_structured(
    {"status": "阻断待确认（单侧路径桩）", "pairs_drawn": [],
     "path_stubs": ["a"], "pending_stubs": [], "pending": []})
z2 = cp.zone_status_structured(
    {"status": "阻断待确认（无路径桩且连通性未证）", "pairs_drawn": [],
     "path_stubs": [], "pending_stubs": [], "pending": []})
check("T5 同前缀不同语义可区分",
      z1["stub_count"] != z2["stub_count"]
      and z1["pending_reason"] != z2["pending_reason"])

# ---- T6 排列不变性（P0-3：输入打乱/改名后分组等价一致）----
def partition_of(groups):
    return frozenset(frozenset(g["members"]) for g in groups)


def content_partition(groups, obslist):
    m = {o["obs_id"]: (o["tile"], o["x"], o["y"]) for o in obslist}
    return frozenset(frozenset(m[i] for i in g["members"])
                     for g in groups)


# T6a 三角关系全排列（A-B、B-C 相容，A-C 不相容）
base = [node("t1/A", "t1", 0, 0), node("t2/B", "t2", 20, 0),
        node("t3/C", "t3", 40, 0)]
ref = partition_of(cp.candidate_groups(list(base), 25.0, "node")[2])
bad = [p for p in itertools.permutations(base)
       if partition_of(cp.candidate_groups(list(p), 25.0, "node")[2])
       != ref]
check("T6a 三角全排列分组一致", not bad,
      "不一致排列数=%d" % len(bad))
# T6b obs_id 改名（字典序反转，内容不变）→ 按内容比较划分一致
renamed = [node("t3/A", "t1", 0, 0), node("t2/B", "t2", 20, 0),
           node("t1/C", "t3", 40, 0)]
c1 = content_partition(cp.candidate_groups(list(base), 25.0,
                                           "node")[2], base)
c2 = content_partition(cp.candidate_groups(list(renamed), 25.0,
                                           "node")[2], renamed)
check("T6b 改名后内容划分一致", c1 == c2,
      "原=%s 改名=%s" % ([sorted(s) for s in c1],
                         [sorted(s) for s in c2]))
# T6c 三角划分不唯一 → 相关组标 ambiguous_partition
_, _, groups, _ = cp.candidate_groups(list(base), 25.0, "node")
check("T6c 三角组标ambiguous",
      any(g["ambiguous_partition"] for g in groups),
      str([(g["members"], g["ambiguous_partition"]) for g in groups]))
# T6d 划分唯一时不误标（两对相距很远的近邻对）
obs = [node("t1/P1", "t1", 0, 0), node("t2/P2", "t2", 10, 0),
       node("t3/Q1", "t3", 500, 0), node("t4/Q2", "t4", 510, 0)]
_, _, groups, _ = cp.candidate_groups(obs, 25.0, "node")
check("T6d 唯一划分不标ambiguous",
      len(groups) == 2
      and not any(g["ambiguous_partition"] for g in groups),
      str([(g["members"], g["ambiguous_partition"]) for g in groups]))
# T6e 较大随机集多轮打乱（节点+区各一组场景）
rng = random.Random(20261205)
big = []
for k in range(4):  # 4 个簇，每簇 3 个不同 tile 的近邻观测
    cx, cy = 200 * k, 100 * k
    for j in range(3):
        big.append(node("t%d/N%d_%d" % (j + 1, k, j), "t%d" % (j + 1),
                        cx + 8 * j, cy + 3 * j))
ref = partition_of(cp.candidate_groups(list(big), 25.0, "node")[2])
bad = 0
for _ in range(50):
    shuffled = list(big)
    rng.shuffle(shuffled)
    if partition_of(cp.candidate_groups(shuffled, 25.0,
                                        "node")[2]) != ref:
        bad += 1
check("T6e 12观测50轮打乱分组一致", bad == 0, "不一致=%d/50" % bad)
zbig = [zone("t1/Z1", "t1", 0, 0), zone("t2/Z2", "t2", 10, 0),
        zone("t3/Z3", "t3", 20, 0), zone("t4/Z4", "t4", 500, 0),
        zone("t5/Z5", "t5", 510, 0)]
ref = partition_of(cp.candidate_groups(list(zbig), 30.0, "zone")[2])
bad = 0
for _ in range(30):
    shuffled = list(zbig)
    rng.shuffle(shuffled)
    if partition_of(cp.candidate_groups(shuffled, 30.0,
                                        "zone")[2]) != ref:
        bad += 1
check("T6e 区观测30轮打乱分组一致", bad == 0, "不一致=%d/30" % bad)

print()
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS")
