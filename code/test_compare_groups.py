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
运行：~/workspace/.py312/python/bin/python3 code/test_compare_groups.py
（系统 python3 标准库损坏时用独立 CPython，见分析记录）。
"""
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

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

print()
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS")
