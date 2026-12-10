# -*- coding: utf-8 -*-
"""验收数据完整性测试（GPT 第十三轮任务 C，2026-12-10）。

覆盖 eval5.anchor_topology_errors 三态口径：
- 正式拓扑：not_applicable（结构上无吸附/切段，计数 0），filter_stats 忽略；
- 候选拓扑 + filter_stats 缺失/不完整：not_assessed（清单与计数全 None），
  绝不输出空清单冒充 0 错误；
- 候选拓扑 + filter_stats 完整：assessed，按原口径复算 wrong_snaps/wrong_cuts。
另验 evaluate_spec 端到端、params.json 旧文件（无 anchor_filter_stats
字段）向后兼容（.get() 得 None → not_assessed，不崩），以及
run_steps5:575 的 "%d" 格式化消费点（正式/已评估候选的计数恒为 int）。
只用合成数据，不跑识别、不动真值、不写验收指标。
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval5

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, detail)


def _node(mid, key, x, y, label, anchor_id=None, anchor_cut=False):
    n = {"machine_id": mid, "key": key, "drawing_xy": [x, y],
         "drawing_label": label, "type": "分支点", "status": "自动通过"}
    if anchor_id is not None:
        n["anchor_id"] = anchor_id
    if anchor_cut:
        n["anchor_cut"] = True
    return n


TRUTH = {"nodes": [
            {"label": "N1", "type": "branch", "x": 100, "y": 100},
            {"label": "IP1", "type": "terminal", "x": 200, "y": 100},
            {"label": "IP2", "type": "terminal", "x": 400, "y": 100}],
         "edges": [], "printed_lengths_all": []}

# ND1↔N1（branch）、ND2↔IP1（terminal）、ND5↔IP2（terminal，切段新建）；
# ND3/ND6 无真值匹配。
NODES = [_node("ND1", ("L", 1), 100, 100, "N1"),
         _node("ND2", ("L", 2), 200, 100, "IP1"),
         _node("ND3", ("L", 3), 300, 300, "未识别"),
         _node("ND5", ("L", 5), 400, 100, "IP2",
               anchor_id="A-cut-ok", anchor_cut=True),
         _node("ND6", ("L", 6), 500, 500, "未识别",
               anchor_id="A-cut-bad", anchor_cut=True)]

FILTER_STATS = {
    "anchors_snapped": [
        {"anchor_id": "A-N-ok", "kind": "N", "node_key": ("L", 1)},
        {"anchor_id": "A-N-bad", "kind": "N", "node_key": ("L", 3)},
        {"anchor_id": "A-T-badkind", "kind": "TERM", "node_key": ("L", 1)},
        {"anchor_id": "A-ghost", "kind": "N", "node_key": ("L", 99)}],
    "term_on_arc_splits": [
        {"anchor_id": "A-cut-ok"},
        {"anchor_id": "A-cut-bad"}]}


def _entities(kind):
    return {"nodes": NODES, "segments": [], "on_segment": [],
            "ocr_classified": [], "topology_kind": kind}


# ---- T1 候选 + filter_stats=None → not_assessed，全 None ----
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"), None,
                                 TRUTH, 8.0)
check("T1.1 候选缺 filter_stats → not_assessed",
      r["status"] == "not_assessed" and r["assessed"] is False, str(r))
check("T1.2 候选缺 filter_stats → 清单与计数全 None",
      r["wrong_snaps"] is None and r["wrong_cuts"] is None
      and r["wrong_snap_count"] is None and r["wrong_cut_count"] is None, str(r))

# ---- T2/T3 候选 + 不完整 filter_stats → not_assessed ----
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"), {},
                                 TRUTH, 8.0)
check("T2 空 dict filter_stats → not_assessed（非“0 错误”）",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))
r = eval5.anchor_topology_errors(
    _entities("候选拓扑（未确认语义）"),
    {"anchors_snapped": FILTER_STATS["anchors_snapped"]}, TRUTH, 8.0)
check("T3 缺 term_on_arc_splits 键 → not_assessed",
      r["status"] == "not_assessed" and r["wrong_cut_count"] is None, str(r))

# ---- T4 候选 + 完整 filter_stats → assessed，复算 3 错吸附 / 1 错切段 ----
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 FILTER_STATS, TRUTH, 8.0)
check("T4.1 候选有 filter_stats → assessed",
      r["status"] == "assessed" and r["assessed"] is True, str(r))
check("T4.2 wrong_snap_count=3（未匹配/种类错/节点不存在）",
      r["wrong_snap_count"] == 3, str(r["wrong_snaps"]))
check("T4.3 wrong_cut_count=1（仅未匹配切段）",
      r["wrong_cut_count"] == 1, str(r["wrong_cuts"]))
check("T4.4 错吸附清单 anchor_id 正确、正确吸附不在内",
      {s["anchor_id"] for s in r["wrong_snaps"]}
      == {"A-N-bad", "A-T-badkind", "A-ghost"}, str(r["wrong_snaps"]))
check("T4.5 错切段清单仅 A-cut-bad，正确切段不在内",
      [s["anchor_id"] for s in r["wrong_cuts"]] == ["A-cut-bad"],
      str(r["wrong_cuts"]))

# ---- T5/T6 正式拓扑：无 filter_stats 也无候选数据 → not_applicable ----
r = eval5.anchor_topology_errors(_entities("正式拓扑"), None, TRUTH, 8.0)
check("T5.1 正式无 filter_stats → not_applicable（不是 not_assessed）",
      r["status"] == "not_applicable" and r["assessed"] is True, str(r))
check("T5.2 正式 → 空清单、计数 0（结构事实）",
      r["wrong_snaps"] == [] and r["wrong_cuts"] == []
      and r["wrong_snap_count"] == 0 and r["wrong_cut_count"] == 0, str(r))
r = eval5.anchor_topology_errors(_entities("正式拓扑"), FILTER_STATS,
                                 TRUTH, 8.0)
check("T6 正式 + 候选 filter_stats → 仍 not_applicable（不误算候选吸附）",
      r["status"] == "not_applicable" and r["wrong_snap_count"] == 0, str(r))

# ---- T7 无 topology_kind → 按候选 fail closed ----
r = eval5.anchor_topology_errors(
    {"nodes": NODES, "segments": [], "on_segment": [], "ocr_classified": []},
    None, TRUTH, 8.0)
check("T7 无 topology_kind 缺数据 → not_assessed（fail closed）",
      r["status"] == "not_assessed", str(r))

# ---- T8/T9 evaluate_spec 端到端 ----
with tempfile.TemporaryDirectory() as td:
    tp = Path(td) / "truth.json"
    tp.write_text(json.dumps(TRUTH, ensure_ascii=False), encoding="utf-8")
    m = eval5.evaluate_spec(_entities("候选拓扑（未确认语义）"), tp, 8.0,
                            bbox=(0, 0, 1000, 1000), filter_stats=None)
    check("T8.1 evaluate_spec 候选缺数据 → not_assessed",
          m["anchor_topology_errors"]["status"] == "not_assessed"
          and m["anchor_topology_errors"]["wrong_snap_count"] is None,
          str(m["anchor_topology_errors"]))
    m = eval5.evaluate_spec(_entities("候选拓扑（未确认语义）"), tp, 8.0,
                            bbox=(0, 0, 1000, 1000), filter_stats=FILTER_STATS)
    check("T8.2 evaluate_spec 候选有数据 → 3/1",
          m["anchor_topology_errors"]["wrong_snap_count"] == 3
          and m["anchor_topology_errors"]["wrong_cut_count"] == 1,
          str(m["anchor_topology_errors"]))
    m = eval5.evaluate_spec(_entities("正式拓扑"), tp, 8.0,
                            bbox=(0, 0, 1000, 1000))
    check("T9 evaluate_spec 正式 → not_applicable",
          m["anchor_topology_errors"]["status"] == "not_applicable"
          and m["anchor_topology_errors"]["wrong_snap_count"] == 0,
          str(m["anchor_topology_errors"]))

# ---- T10 params.json 向后兼容：旧文件无字段 → None → not_assessed ----
old_block = {"nodes": [], "segments": []}  # 旧 params.json 的 candidate_topology
check("T10.1 旧 params 无 anchor_filter_stats → .get() 得 None",
      old_block.get("anchor_filter_stats") is None)
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 old_block.get("anchor_filter_stats"),
                                 TRUTH, 8.0)
check("T10.2 旧 params → not_assessed，不崩",
      r["status"] == "not_assessed", str(r))
new_block = {"anchor_filter_stats": FILTER_STATS}
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 new_block.get("anchor_filter_stats"),
                                 TRUTH, 8.0)
check("T10.3 新 params 有字段 → assessed 3/1",
      r["status"] == "assessed" and r["wrong_snap_count"] == 3
      and r["wrong_cut_count"] == 1, str(r))

# ---- T11 run_steps5:575 "%d" 消费点：正式/已评估候选计数恒为 int ----
try:
    formal_ate = eval5.anchor_topology_errors(_entities("正式拓扑"), None,
                                              TRUTH, 8.0)
    cand_ate = eval5.anchor_topology_errors(
        _entities("候选拓扑（未确认语义）"), FILTER_STATS, TRUTH, 8.0)
    s = "错误吸附%d处、错误切段%d处" % (
        formal_ate["wrong_snap_count"], formal_ate["wrong_cut_count"])
    s += " / " + "错误吸附%d处、错误切段%d处" % (
        cand_ate["wrong_snap_count"], cand_ate["wrong_cut_count"])
    check("T11 %d 格式化不崩（正式 0/0、候选 3/1）",
          s == "错误吸附0处、错误切段0处 / 错误吸附3处、错误切段1处", s)
except TypeError as e:
    check("T11 %d 格式化不崩（正式 0/0、候选 3/1）", False, str(e))

# ---- T12 畸形条目（冷读 C-🟡1，2026-12-10）：守卫只验两值是 list
# 时这 4 种全崩；修后一律 not_assessed、不崩 ----
def _fs(snapped, splits):
    return {"anchors_snapped": snapped, "term_on_arc_splits": splits}


r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 _fs([{"anchor_id": "A", "kind": "N"}], []),
                                 TRUTH, 8.0)
check("T12.1 吸附条目缺 node_key → not_assessed（旧实现 KeyError）",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 _fs([{"anchor_id": "A",
                                       "node_key": ("L", 1)}], []),
                                 TRUTH, 8.0)
check("T12.2 吸附条目缺 kind → not_assessed（旧实现 KeyError）",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 _fs(["oops"], []), TRUTH, 8.0)
check("T12.3 吸附条目非 dict → not_assessed（旧实现 TypeError）",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 _fs([], [{}]), TRUTH, 8.0)
check("T12.4 切段条目缺 anchor_id → not_assessed（旧实现 KeyError）",
      r["status"] == "not_assessed" and r["wrong_cut_count"] is None, str(r))
# T12.5 混合：一条好条目 + 一条畸形 → 整体 not_assessed（不部分评估）
r = eval5.anchor_topology_errors(_entities("候选拓扑（未确认语义）"),
                                 _fs([FILTER_STATS["anchors_snapped"][0],
                                      {"anchor_id": "A-bad"}],
                                     FILTER_STATS["term_on_arc_splits"]),
                                 TRUTH, 8.0)
check("T12.5 好坏混合条目 → 整体 not_assessed",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))

# ---- T13 topology_kind=None（冷读 C-🟢1）：旧实现 .startswith 崩 ----
try:
    r = eval5.anchor_topology_errors(
        {"nodes": NODES, "segments": [], "on_segment": [],
         "ocr_classified": [], "topology_kind": None},
        FILTER_STATS, TRUTH, 8.0)
    check("T13.1 topology_kind=None + 完整数据 → 不崩、按候选 assessed 3/1",
          r["status"] == "assessed" and r["wrong_snap_count"] == 3
          and r["wrong_cut_count"] == 1, str(r))
except AttributeError as e:
    check("T13.1 topology_kind=None + 完整数据 → 不崩、按候选 assessed 3/1",
          False, str(e))
r = eval5.anchor_topology_errors(
    {"nodes": NODES, "segments": [], "on_segment": [],
     "ocr_classified": [], "topology_kind": None},
    None, TRUTH, 8.0)
check("T13.2 topology_kind=None + 缺数据 → not_assessed",
      r["status"] == "not_assessed" and r["wrong_snap_count"] is None, str(r))

# ---- T14 run_steps5 报告行 None 计数守卫（冷读 C-🟢2 / Gimi P1）----
import run_steps5
check("T14.1 None 计数不崩、印“未评估”",
      run_steps5.format_anchor_error_counts(
          {"wrong_snap_count": None, "wrong_cut_count": None})
      == "错误吸附未评估处、错误切段未评估处")
check("T14.2 int 计数口径不变（3/1）",
      run_steps5.format_anchor_error_counts(
          {"wrong_snap_count": 3, "wrong_cut_count": 1})
      == "错误吸附3处、错误切段1处")
check("T14.3 正式 0/0 口径不变",
      run_steps5.format_anchor_error_counts(
          {"wrong_snap_count": 0, "wrong_cut_count": 0})
      == "错误吸附0处、错误切段0处")

print("\n%d PASS / %d FAIL" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
