# -*- coding: utf-8 -*-
"""R2 全局卡扣区测试（GPT R55 第二轮复核 P0-2，2026-12-05）。

覆盖：
- T1 区对证据：完整对完整 IoU=1 compatible；碎片被包含
  compatible（尺寸豁免）；重叠不足拒；reconnected 与 uncut
  阳性机制互斥拒；blocked 与 reconnected 不矛盾（blocked=未证
  不是反证）；路径桩切线垂直拒（邻近路径方向）；stub_count
  差大不作硬门（只作证据）；
- T2 全局区成组：两 tile 同区成一组 probable；同 tile 两区
  永不同组；三观测链式（A-B、B-C compatible，A-C 不 compatible）
  complete-link 不传递合并；全无节点/桩/接续证据 → 排除类型；
- T3 区-弧关系五分类：穿过/进入/离开/整弧在区内/仅靠近/无关联；
- T4 经区候选接续：正样本（两弧对侧终止+切线对齐→probable）；
  切线不对齐不建；困难样本（弧仅靠近区不进入→不建）；排除区
  不建接续；
- T5 负样本真实数据：T_r02_c05/T_r03_c05 连接器视图误报区
  （无眼圈节点/无路径桩）→ non_path_region_suspected；同 tile
  有节点的区 → clip_zone；
- T6 CZ07 回归（读 qa/stitch_pilot/stitch_result_14tiles_baseline.json）：四观测
  同一全局区 probable、关联眼圈全局节点、竖线穿过关系；第五
  观测（T2_r02_c03，不在拼接 tile 集）与 GZ009 代表成员证据
  compatible；confirmed 恒 0；排除区入未接通清单且无接续。
运行：python3 code/test_stitch_zones.py
（本地依赖目录缺省取项目上级 .pylibs，可用环境变量
HARNESS_LOCAL_LIBS 指定；Windows 按 requirements.txt 安装。）
"""
import json
import os
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import config  # noqa: E402
import stitch_pilot as sp  # noqa: E402

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def mk_zone(oid, tile, bbox, w_px=148, h_px=96, fragment=False,
            node=True, state="reconnected", stubs=2, tangents=None):
    if tangents is None:
        tangents = [[0.0, -1.0], [0.0, 1.0]]
    reason = None
    if state == "blocked":
        reason = ("no_path_stub_connectivity_unproven" if stubs == 0
                  else "single_side_stub" if stubs == 1
                  else "pairing_below_threshold")
    return {
        "observation_id": oid, "kind": "clip_zone", "tile": tile,
        "run_id": "synthetic", "local_id": oid.rsplit(":", 1)[-1],
        "drawing": [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        "bbox_px": [0, 0, w_px, h_px], "bbox_drawing": list(bbox),
        "w_px": w_px, "h_px": h_px, "is_fragment": fragment,
        "has_eyelet_node": node, "status": "synthetic",
        "status_structured": {
            "continuation_state": state, "stub_count": stubs,
            "pending_stub_count": 0, "pending_reason": reason,
            "pending_reasons_raw": [], "connectivity_evidence": "synthetic",
            "status_text": "synthetic"},
        "n_path_stubs": stubs, "n_pairs_drawn": 1 if state == "reconnected" else 0,
        "path_stub_ids": [], "stub_tangents_drawing": tangents,
    }


B = [100.0, 100.0, 118.5, 112.0]  # 148x96px @8px/单位

# ---------- T1 区对证据 ----------
ev = sp.zone_pair_evidence(mk_zone("r:t1:CZ01", "t1", B),
                           mk_zone("r:t2:CZ01", "t2", B))
check("T1 完整对完整 IoU=1 compatible",
      ev["compatible"] and ev["bbox_iou"] == 1.0)
frag = [104.0, 100.0, 111.25, 103.25]  # 58x26px 碎片，被 B 包含
ev = sp.zone_pair_evidence(
    mk_zone("r:t1:CZ07", "t1", frag, 58, 26, fragment=True,
            state="blocked", stubs=1),
    mk_zone("r:t2:CZ01", "t2", B))
check("T1 碎片被包含 compatible（尺寸豁免）",
      ev["compatible"] and ev["bbox_contain_frac_smaller"] == 1.0
      and ev["either_fragment"])
ev = sp.zone_pair_evidence(mk_zone("r:t1:CZ01", "t1", B),
                           mk_zone("r:t2:CZ09", "t2",
                                   [200.0, 100.0, 218.5, 112.0]))
check("T1 重叠不足拒", not ev["compatible"] and not ev["overlap_ok"])
ev = sp.zone_pair_evidence(mk_zone("r:t1:CZ01", "t1", B,
                                   state="reconnected"),
                           mk_zone("r:t2:CZ01", "t2", B, state="uncut",
                                   stubs=0))
check("T1 reconnected 与 uncut 阳性机制互斥拒",
      not ev["compatible"] and not ev["state_ok"])
ev = sp.zone_pair_evidence(mk_zone("r:t1:CZ01", "t1", B,
                                   state="blocked", stubs=1),
                           mk_zone("r:t2:CZ01", "t2", B,
                                   state="reconnected"))
check("T1 blocked 与 reconnected 不矛盾（未证≠反证）", ev["compatible"])
ev = sp.zone_pair_evidence(
    mk_zone("r:t1:CZ01", "t1", B, tangents=[[0.0, -1.0]]),
    mk_zone("r:t2:CZ01", "t2", B, tangents=[[1.0, 0.0]]))
check("T1 路径桩切线垂直拒（邻近路径方向）",
      not ev["compatible"] and not ev["tangent_ok"]
      and ev["stub_tangent_min_angle_deg"] == 90.0)
ev = sp.zone_pair_evidence(mk_zone("r:t1:CZ01", "t1", B, stubs=4),
                           mk_zone("r:t2:CZ01", "t2", B, stubs=0,
                                   state="blocked"))
check("T1 stub_count 差大不作硬门（只作证据）",
      ev["compatible"] and ev["stub_count_diff"] == 4)

# ---------- T2 全局区成组 ----------
gz, edges, _ = sp.build_global_zones(
    [mk_zone("r:t1:CZ01", "t1", B), mk_zone("r:t2:CZ01", "t2", B)],
    [], {})
check("T2 两 tile 同区成一组 probable",
      len(gz) == 1 and gz[0]["merge_status"] == "probable_match"
      and len(gz[0]["source_observations"]) == 2)
gz, _, _ = sp.build_global_zones(
    [mk_zone("r:t1:CZ01", "t1", B), mk_zone("r:t1:CZ02", "t1", B)],
    [], {})
check("T2 同 tile 两区永不同组", len(gz) == 2)
# 链式：A(t1) 与 B(t2) 同尺寸；C(t3) 尺寸差 20px 与 A 不
# compatible、与 B 也不 compatible（尺寸差同）——构造 A-C 尺寸
# 差超限而 A-B、B-C 均可：B 取中间尺寸 158px（与 A 差 10、
# 与 C 差 10，A 与 C 差 20）
gz, _, _ = sp.build_global_zones(
    [mk_zone("r:t1:CZ01", "t1", B, 148, 96),
     mk_zone("r:t2:CZ01", "t2", B, 158, 96),
     mk_zone("r:t3:CZ01", "t3", B, 168, 96)], [], {})
check("T2 链式不传递合并（complete-link）",
      len(gz) == 2
      and sorted(len(g["source_observations"]) for g in gz) == [1, 2])
gz, _, _ = sp.build_global_zones(
    [mk_zone("r:t1:CZ01", "t1", B, node=False, state="blocked",
             stubs=0, tangents=[])], [], {})
check("T2 全无节点/桩/接续证据 → 排除类型",
      gz[0]["type_candidate"] == "non_path_region_suspected")

# ---------- T3 区-弧关系五分类 ----------
ZB = [0.0, 0.0, 10.0, 10.0]
rel, _ = sp.zone_arc_relation(ZB, [[5, -10], [5, 5], [5, 20]])
check("T3 穿过 passes_through", rel == "passes_through")
rel, _ = sp.zone_arc_relation(ZB, [[5, -10], [5, 5]])
check("T3 进入 enters", rel == "enters")
rel, _ = sp.zone_arc_relation(ZB, [[5, 5], [5, 20]])
check("T3 离开 leaves", rel == "leaves")
rel, _ = sp.zone_arc_relation(ZB, [[2, 2], [8, 8]])
check("T3 整弧在区内 inside_zone", rel == "inside_zone")
rel, ev = sp.zone_arc_relation(ZB, [[12, -10], [12, 20]])
check("T3 仅靠近 near_only（距 2<=%.0f）"
      % config.STITCH_ZONE_NEAR_TOL_UNITS,
      rel == "near_only" and ev["min_dist_units"] == 2.0)
rel, _ = sp.zone_arc_relation(ZB, [[30, -10], [30, 20]])
check("T3 无关联 none", rel == "none")

# ---------- T4 经区候选接续 ----------
def mk_gz(gid, ztype="clip_zone"):
    return {"global_zone_id": gid, "bbox_drawing": ZB,
            "center_drawing": [5.0, 5.0], "type_candidate": ztype,
            "associated_global_nodes": ["GN001"]}


def mk_ga(gid, pts):
    return {"global_arc_id": gid,
            "points_drawing": [list(p) for p in pts]}


arc_a = mk_ga("GA001", [[5, -10], [5, 2]])    # 终止于区内下部
arc_b = mk_ga("GA002", [[5, 8], [5, 20]])     # 起于区内上部
rep = {"GA001": {"tangent_a_px": [0, 1], "tangent_b_px": [0, 1]},
       "GA002": {"tangent_a_px": [0, 1], "tangent_b_px": [0, 1]}}
rels, _ = sp.build_zone_arc_relations([mk_gz("GZ001")], [arc_a, arc_b])
zc = sp.build_zone_continuations([mk_gz("GZ001")], [arc_a, arc_b],
                                 rels, rep)
check("T4 正样本：对侧终止+切线对齐 → probable 经区接续",
      len(zc) == 1 and zc[0]["status"] == "probable"
      and zc[0]["enters_traversal"] is False
      and zc[0]["clip_node_global_ids"] == ["GN001"])
rep_bad = {"GA001": {"tangent_a_px": [0, 1], "tangent_b_px": [0, 1]},
           "GA002": {"tangent_a_px": [1, 0], "tangent_b_px": [1, 0]}}
zc = sp.build_zone_continuations([mk_gz("GZ001")], [arc_a, arc_b],
                                 rels, rep_bad)
check("T4 切线不对齐不建接续", len(zc) == 0)
arc_near = mk_ga("GA003", [[12, -10], [12, 20]])  # 仅靠近，不进入
rels2, _ = sp.build_zone_arc_relations([mk_gz("GZ001")],
                                       [arc_a, arc_near])
zc = sp.build_zone_continuations([mk_gz("GZ001")], [arc_a, arc_near],
                                 rels2, rep)
check("T4 困难样本：弧仅靠近区不连接 → 不建接续",
      len(zc) == 0
      and any(r["relation"] == "near_only" for r in rels2))
zc = sp.build_zone_continuations(
    [mk_gz("GZ001", "non_path_region_suspected")], [arc_a, arc_b],
    rels, rep)
check("T4 排除区不建接续", len(zc) == 0)

# ---------- T5 负样本真实数据 ----------
def load_zone_obs(rel):
    d = json.loads((_PROJECT_ROOT / rel).read_text(encoding="utf-8"))
    bbox = d["boundary_continuation"]["tile_bbox_drawing"]
    nz = {n["zone_id"] for n in d["clip_eyelet_nodes"]}
    return {c["zone_id"]: sp.make_zone_observation(
        d["run_id"], d["tile"], bbox, c, nz) for c in d["channels"]}


neg1 = load_zone_obs("qa/work_T_r02_c05/channel_fix_20261204_234019.json")
neg2 = load_zone_obs("qa/work_T_r03_c05/channel_fix_20261204_234051.json")
for zobs, zids in ((neg1, ["CZ01", "CZ03", "CZ05", "CZ06"]),
                   (neg2, ["CZ01", "CZ02"])):
    for zid in zids:
        t, _ = sp.classify_zone_type([zobs[zid]])
        check("T5 负样本 %s/%s → 排除类型" % (zobs[zid]["tile"], zid),
              t == "non_path_region_suspected")
for zid in ("CZ02", "CZ04"):
    t, _ = sp.classify_zone_type([neg1[zid]])
    check("T5 T_r02_c05/%s 有节点 → clip_zone" % zid, t == "clip_zone")

# ---------- T6 CZ07 回归（真实结果） ----------
res = json.loads((_PROJECT_ROOT / config.STITCH_RESULT_14TILES_BASELINE_REL)
                 .read_text(encoding="utf-8"))
cz07 = [g for g in res["global_zones"]
        if any(m["tile"] == "tileA" and m["local_id"] == "CZ07"
               for m in g["members"])]
# 扩块后 CZ07 区观测 4→6（新增 T2_r02_c03/CZ09、T_r02_c03/CZ04），
# 全局编号随规范序重排——断言按来源观测定位，不认旧编号
check("T6 CZ07 六观测同一全局区",
      len(cz07) == 1 and len(cz07[0]["source_observations"]) == 6
      and cz07[0]["merge_status"] == "probable_match")
gz9 = cz07[0] if cz07 else {"global_zone_id": None,
                            "associated_global_nodes": []}
cz_node = [g for g in res["global_nodes"]
           if any("T2_r03_c03:CLN01" in s
                  for s in g["source_observations"])]
check("T6 CZ07 区关联眼圈全局节点（按来源观测定位）",
      len(cz_node) == 1
      and gz9["associated_global_nodes"]
      == [cz_node[0]["global_node_id"]])
through = [r for r in res["zone_arc_relations"]
           if r["global_zone_id"] == gz9["global_zone_id"]
           and r["relation"] == "passes_through"]
cz_arc_ids = {g["global_arc_id"] for g in res["global_arcs"]
              if any(k in " ".join(g["source_observations"])
                     for k in ("T2_r03_c03:ARC001", "T_r02_c03:ARC036"))}
check("T6 CZ07 竖线穿过关系（整段/全长弧 passes_through）",
      any(r["global_arc_id"] in cz_arc_ids for r in through))
# 第五观测 T2_r02_c03（不在拼接 tile 集）：物理 CZ07 在该块
# 局部编号为 CZ09（区编号是块内局部的，同名 CZ07 是另一区）
fifth = load_zone_obs(
    "qa/work_T2_r02_c03/channel_fix_20261204_235946.json")
tile_a = load_zone_obs("qa/work_tileA/channel_fix_20261204_233711.json")
t2c03 = load_zone_obs(
    "qa/work_T2_r03_c03/channel_fix_20261205_000035.json")
ev5a = sp.zone_pair_evidence(fifth["CZ09"], tile_a["CZ07"])
ev5b = sp.zone_pair_evidence(fifth["CZ09"], t2c03["CZ01"])
check("T6 第五观测 T2_r02_c03/CZ09 与 GZ009 成员 compatible",
      ev5a["compatible"] and ev5b["compatible"])
check("T6 全局区 confirmed 恒 0",
      res["status_counts"]["zones"].get("confirmed_match", 0) == 0
      and all(g["merge_status"] != "confirmed_match"
              for g in res["global_zones"]))
exc = [g for g in res["global_zones"]
       if g["type_candidate"] == "non_path_region_suspected"]
check("T6 排除区入未接通清单且无经区接续",
      len(exc) >= 1
      and all(any(u["kind"] == "zone_excluded_non_path"
                  and u["id"] == g["global_zone_id"]
                  for u in res["unconnected"]) for g in exc)
      and all(z["global_zone_id"] != g["global_zone_id"]
              for z in res["zone_continuations"] for g in exc))

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
sys.exit(1 if fails else 0)
