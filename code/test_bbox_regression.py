# -*- coding: utf-8 -*-
"""BBOX 回归测试（ACC-1，2026-12-07）。

根因：bind.px_to_drawing 曾读全局 config.BBOX（tileA 框），批量跑
recognize_tile 没按块设置，导致 65 块节点整体偏移，T_r03_c04 验收 0 分。
修法：换算 bbox 必传（没传就报错），config.BBOX 全局默认值已删。
本文件只用纯函数 + 已存产物文件，快跑，无 Kaggle、无 OCR、无渲染。

运行：PYTHONPATH=.pylibs python3 code/test_bbox_regression.py（exit 0 全绿）

2026-12-08 GPT 第十一轮复审处置（P1-01/P1-02/G-01/G-02）：
T5 不再“状态非空即通过”，改按 config.T5_* 白名单校验（实现见
t5_gate_tile）；连接器 bbox_drawing 纳入入框检查；失败时输出全量
明细并写 qa/tiles/T5_failures_<时间戳>.json；T1 补 eval3/run_pilot2
守卫具名断言；T6 为门禁反例（真实样本回归 + 变异反例）。
"""
import copy
import json
import math
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bind as bind1
import bind2
import config
import eval3
import eval5
import run_pilot2

PASS = []


def ok(cond, name, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not cond) else ""))


TILEA = tuple(config.TILEA_BBOX)          # (26400, 550, 26800, 850)
R03C04 = (26910.0, 174.0, 27310.0, 474.0)  # T_r03_c04 manifest bbox_drawing
PPU = 8.0

# T1：bbox 不传就报错（防御性断言，入口即停；每个断言具名，G-01）
T1_CASES = (
    ("bind.px_to_drawing",
     lambda: bind1.px_to_drawing(100, 100, PPU)),
    ("bind.build_entities",
     lambda: bind1.build_entities({"logical_nodes": [], "arcs": []}, [], PPU)),
    ("bind2.build_entities2",
     lambda: bind2.build_entities2({"logical_nodes": [], "arcs": []}, [], PPU)),
    ("eval5.evaluate_spec",
     lambda: eval5.evaluate_spec({"nodes": [], "segments": [], "on_segment": [],
                                  "ocr_classified": []}, "nope.json", PPU)),
    ("eval3.evaluate_spec",
     lambda: eval3.evaluate_spec({"nodes": []}, "nope.json", PPU)),
    ("run_pilot2.run_once",
     lambda: run_pilot2.run_once(None, None, [], PPU)),
)
for _name, _fn in T1_CASES:
    try:
        _fn()
        ok(False, "T1 %s 不传 bbox 应报错" % _name)
    except ValueError as e:
        ok("bbox" in str(e), "T1 %s 不传 bbox 报错" % _name, str(e))

# T2：同一像素，两块框换算结果必须不同，差值正好是框原点差（ACC-1 反例）
a = bind1.px_to_drawing(1600, 1200, PPU, TILEA)
b = bind1.px_to_drawing(1600, 1200, PPU, R03C04)
ok(abs((b[0] - a[0]) - 510.0) < 1e-9 and abs((b[1] - a[1]) + 376.0) < 1e-9,
   "T2 两块换算差 (+510,-376)", (a, b))

# T3：角点映射进框（左上像素 -> 框左上，右下像素 -> 框右下）
ok(bind1.px_to_drawing(0, 0, PPU, R03C04) == (26910.0, 474.0), "T3 左上角点进框")
ok(bind1.px_to_drawing(3200, 2400, PPU, R03C04) == (27310.0, 174.0), "T3 右下角点进框")

# T4：显式传框后，build_entities2 节点 drawing_xy 落在框内（合成最小输入）
tr = {"logical_nodes": [
    {"key": ("L", 0), "kind": "J", "y": 1200.0, "x": 1600.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 1), "kind": "J", "y": 1200.0, "x": 1700.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []}],
    "arcs": [{"pixels": [(1200, x) for x in range(1600, 1701)],
              "keys": [("L", 0), ("L", 1)], "n_px": 101, "spur": False}]}
ent = bind2.build_entities2(tr, [], PPU, bbox=R03C04,
                            topology_kind="候选拓扑（未确认语义）")
inside = all(R03C04[0] - 1 <= n["drawing_xy"][0] <= R03C04[2] + 1
             and R03C04[1] - 1 <= n["drawing_xy"][1] <= R03C04[3] + 1
             for n in ent["nodes"])
ok(len(ent["nodes"]) == 2 and inside, "T4 合成两节点落在 R03C04 框内",
   [n["drawing_xy"] for n in ent["nodes"]])


_EVIDENCE_END_OK = set(" \t\r\n()[]，、；;:/,：")  # 证据数字后允许的字段边界字符


def _evidence_int(evidence, pattern):
    """从 program_evidence 证据串取整数；取不到/格式异常返回 None（fail-closed）。

    锚定规则（第十二轮 P2-02）：同一字段在串中只能出现一次；字段须在字段
    边界开始（串首或空白后）；数字后须跟字段边界（串尾、空白或 ()[]，、；;:/,：
    之一）。数字后跟字母/小数点等尾缀（如 走廊px=0oops、正式弧0x）、字段
    重复、字段缺失，均视为格式异常，返回 None。生产端 %d 只产非负整数，
    不接受负数/浮点。"""
    ev = evidence or ""
    matches = list(re.finditer(pattern, ev))
    if len(matches) != 1:
        return None
    m = matches[0]
    if m.start() > 0 and ev[m.start() - 1] not in " \t\r\n":
        return None
    end = m.end(1)
    if end < len(ev) and ev[end] not in _EVIDENCE_END_OK:
        return None
    return int(m.group(1))


# 条件步骤证据解析表（步骤、证据正则、证据名、为 0 判定、合法空块原因）。
# 步骤集合须与 config.T5_CONDITIONAL_STEPS 一致（下有 ok 断言防漂移）；
# 正则是证据串格式的逻辑，不进 config（config 只放口径参数）。
_T5_COND = (
    ("S2b", r"走廊px=(\d+)", "走廊px",
     lambda v: v == 0,
     "S2b失败合法空块：走廊px=0、节点0"),
    ("S4", r"正式弧(\d+)", "正式弧",
     lambda v: v == 0,
     "S4失败合法空块：正式弧0、候选弧0、节点0"),
    ("S5+S6", r"ocr=(\d+)", "OCR条数",
     lambda v: v == 0,
     "S5+S6失败合法空块：OCR=0、节点0"),
    ("S5b", r"merged=(\d+)", "合并OCR条数",
     lambda v: v == 0,
     "S5b失败合法空块：合并OCR=0、节点0"),
)


def t5_gate_tile(params, bbox, tid):
    """单块 T5 门禁（口径唯一定义见 config.T5_*，2026-12-08 第十一轮
    处置、第十二轮处置）。

    返回 (bad, empty_reason, counts)：bad 为该块失败原因串列表（空=通过）；
    empty_reason 为合法空块原因串（非空块为 None）；counts=(节点数, 对象数,
    连接器数)。状态机只有 完成/失败；“失败”字符串非空也不算通过。
    """
    tol = config.T5_BBOX_TOL_MM
    bad = []
    if params.get("bbox_drawing") != list(bbox) and params.get("bbox_drawing") != bbox:
        bad.append("自记框 %s 不等于 manifest 框 %s"
                   % (params.get("bbox_drawing"), bbox))
    if params.get("tile") != tid:
        bad.append("自记 tile %s 不等于块号 %s" % (params.get("tile"), tid))
    # P1-01（第十二轮）：构造映射前先统一步骤名；任何重复步骤均 fail，
    # 不取 first-wins/last-wins；缺 step 字段、非字符串/空步骤名等畸形
    # 记录给可追溯失败原因，不许异常中断。旧字典推导式会静默后写覆盖
    # 前写，一条“失败”可被另一条“完成”掩盖。
    raw_steps = params.get("steps", [])
    if not isinstance(raw_steps, list):
        bad.append("steps 不是列表（%r），fail-closed" % (raw_steps,))
        raw_steps = []
    steps = {}
    _seen = {}
    for rec in raw_steps:
        if not isinstance(rec, dict):
            bad.append("steps 含非对象记录 %r，fail-closed" % (rec,))
            continue
        name = rec.get("step")
        if not isinstance(name, str) or not name:
            bad.append("steps 含缺失/空/非字符串步骤名记录 %r，fail-closed"
                       % (rec,))
            continue
        if name in _seen:
            bad.append("steps 重复 %s（第 %d 次出现），拒绝后写覆盖" % (name, _seen[name] + 1))
            _seen[name] += 1
            continue
        _seen[name] = 1
        steps[name] = rec
    for s in config.T5_EXPECTED_STEPS:
        if s not in steps:
            bad.append("steps 缺 %s" % s)
            continue
        st = steps[s].get("program_status")
        if not st:
            bad.append("steps %s 状态空" % s)
        elif st not in ("完成", "失败"):
            bad.append("steps %s 状态非法 %r（只允许 完成/失败）" % (s, st))
        elif s in config.T5_MUST_COMPLETE_STEPS and st != "完成":
            bad.append("%s 状态=%s，必须完成" % (s, st))
    n_formal = len(params.get("formal_topology", {}).get("nodes", []))
    n_cand = len(params.get("candidate_topology", {}).get("nodes", []))
    tile_nodes = n_formal + n_cand

    def _s4_empty_ok(ev):
        """S4 零节点空块的弧约束（第十二轮 P1-02）：正式弧与候选弧计数
        必须同时为 0，且两套 segments 为空。返回 None=通过，否则返回
        失败原因。params.json 不存 arcs 列表，segments 是弧的落盘结构
        （40/40 真实 0 节点块 segments 全空，2026-12-08 实测）。"""
        fa = _evidence_int(ev, r"正式弧(\d+)")
        ca = _evidence_int(ev, r"候选弧(\d+)")
        if fa is None or ca is None:
            return "S4 证据串无法解析正式弧/候选弧（%s），fail-closed" % ev
        if fa != 0 or ca != 0:
            return "S4 正式弧=%d、候选弧=%d，不满足合法空块条件（须均为 0）" % (fa, ca)
        n_seg = (len(params.get("formal_topology", {}).get("segments", []))
                 + len(params.get("candidate_topology", {}).get("segments", [])))
        if n_seg != 0:
            return "S4 正式弧/候选弧均为 0 但 segments=%d>0，矛盾，必须 fail" % n_seg
        return None

    n_objects = len(params.get("objects", []))
    n_connectors = 0
    # 条件步骤失败：仅当满足合法空块条件才放行，否则 fail；证据取不到 fail-closed。
    empty_reasons = []
    for step, pat, label, is_zero, reason_tpl in _T5_COND:
        rec = steps.get(step)
        if rec is None or rec.get("program_status") != "失败":
            continue
        ev = rec.get("program_evidence", "")
        v = _evidence_int(ev, pat)
        if v is None:
            bad.append("%s 失败但证据串无法解析（%s），fail-closed" % (step, ev))
        elif not is_zero(v):
            bad.append("%s 失败但 %s=%d，不满足合法空块条件（须为 0 且节点数为 0，"
                       "当前节点数=%d）" % (step, label, v, tile_nodes))
        elif tile_nodes != 0:
            bad.append("%s 失败但节点数=%d>0，矛盾，必须 fail" % (step, tile_nodes))
        else:
            if step == "S4":
                why = _s4_empty_ok(ev)
                if why is not None:
                    bad.append("%s 失败但%s" % (step, why))
                    continue
            empty_reasons.append("%s（证据：%s）" % (reason_tpl, ev))
    # 0 节点块：只允许合法空块原因，逐块记原因。
    empty_reason = None
    if tile_nodes == 0:
        if empty_reasons:
            empty_reason = "; ".join(empty_reasons)
        else:
            s4_ev = (steps.get("S4") or {}).get("program_evidence", "")
            why = _s4_empty_ok(s4_ev)
            if why is None:
                # T_r03_c06 一例：S4 记“完成”但正式弧 0、候选弧 0、节点 0
                # （仅毛刺弧、无主干），与 S4 失败空块同属无主干空块，单列
                # 原因，不判 fail。
                empty_reason = ("0节点合法空块：S4完成但正式弧0、候选弧0"
                                "（仅毛刺弧/无主干）、节点0（证据：%s）" % s4_ev)
            else:
                bad.append("0节点块无合法空块原因（%s）" % why)
    # 节点 / 对象 / 连接器框入框（容差 config.T5_BBOX_TOL_MM，单位 mm）。
    for tag in ("formal_topology", "candidate_topology"):
        for n in params.get(tag, {}).get("nodes", []):
            x, y = n["drawing_xy"]
            if not (bbox[0] - tol <= x <= bbox[2] + tol
                    and bbox[1] - tol <= y <= bbox[3] + tol):
                bad.append("%s %s drawing_xy=%s 框外 bbox=%s"
                           % (tag, n["machine_id"], n["drawing_xy"], bbox))
        for c in params.get(tag, {}).get("connectors", []):
            n_connectors += 1
            cb = c.get("bbox_drawing")
            cid = c.get("connector_id") or c.get("machine_id") or "?"
            if not cb:
                bad.append("%s 连接器 %s 缺 bbox_drawing" % (tag, cid))
            elif not (bbox[0] - tol <= cb[0] and bbox[1] - tol <= cb[1]
                      and cb[2] <= bbox[2] + tol and cb[3] <= bbox[3] + tol):
                bad.append("%s 连接器 %s bbox_drawing=%s 框外 bbox=%s"
                           % (tag, cid, cb, bbox))
    # P2-01（第十二轮）：对象框缺失/空值/长度错/非数值/反向框即 fail，与
    # 连接器“缺框即 fail”口径一致；65 块 2835 个对象实测全有框，收紧不
    # 影响真实数据（2026-12-08 实测：缺框 0、长度错 0、反向框 0）。
    for o in params.get("objects", []):
        if not isinstance(o, dict):
            bad.append("对象记录非对象 %r，fail-closed" % (o,))
            continue
        b = o.get("bbox_drawing")
        oid = o.get("object_id") or "?"
        if not b:
            bad.append("对象 %s 缺 bbox_drawing" % oid)
        elif not isinstance(b, (list, tuple)) or len(b) != 4:
            bad.append("对象 %s bbox_drawing 长度错误（须为 4）：%r" % (oid, b))
        elif not all((isinstance(v, int) and not isinstance(v, bool))
                     or (isinstance(v, float) and math.isfinite(v))
                     for v in b):
            # 冷读 Y-1（第十二轮）：非数值元素会在反向比较抛 TypeError，
            # 中断整个 T5 门禁（主循环无 try/except，不出汇总、不写 JSON），
            # 须先守卫、记 fail，不许异常外泄。int 只判类型（math.isfinite
            # 对超大 int 抛 OverflowError，复审 R-1）；float 才判有限。
            bad.append("对象 %s bbox_drawing 含非数值元素：%r" % (oid, b))
        elif b[2] < b[0] or b[3] < b[1]:
            bad.append("对象 %s bbox_drawing=%s 反向框（x2<x1 或 y2<y1）"
                       % (oid, b))
        elif not (bbox[0] - tol <= b[0] and bbox[1] - tol <= b[1]
                  and b[2] <= bbox[2] + tol and b[3] <= bbox[3] + tol):
            bad.append("对象 %s bbox_drawing=%s 框外 bbox=%s"
                       % (oid, b, bbox))
    return bad, empty_reason, (tile_nodes, n_objects, n_connectors)


ok(tuple(s for s, _, _, _, _ in _T5_COND) == config.T5_CONDITIONAL_STEPS,
   "T5 条件步骤集合与 config.T5_CONDITIONAL_STEPS 一致",
   [s for s, _, _, _, _ in _T5_COND])


# T5：65 块已存 params.json 门禁（ACC-1 守门；重跑前会失败）
# 2026-12-08 冷读 Y-2 + Gimi 建议加固：①去掉 break，收集该块全部越界
# 节点再报；②自框校验（params 自记框须等于 manifest 框、tile 须等于块
# 号，防错拷邻块文件——相邻块重叠 60 单位）；③steps 全齐（8 步名都在、
# program_status 已记录，证明该块真跑过，不是空文件）；④对象框入框。
# 2026-12-08 第十一轮处置：③改为白名单状态校验（见 t5_gate_tile），
# 连接器框入框，0 节点块逐块记合法空块原因，失败写全量 JSON。
ROOT = Path(__file__).resolve().parent.parent
man = json.loads((ROOT / "qa" / "tiles" / "manifest.json").read_text(encoding="utf-8"))
bad_tiles, checked, n_nodes, n_objects, n_connectors = [], 0, 0, 0, 0
empty_tiles = []  # [(tile_id, 合法空块原因)]，逐块记原因
for t in man["tiles"]:
    tid = t["tile_id"]
    bbox = t["bbox_drawing"]
    pj = ROOT / "qa" / "tiles" / tid / "params.json"
    if not pj.is_file():
        bad_tiles.append((tid, "缺 params.json"))
        continue
    params = json.loads(pj.read_text(encoding="utf-8"))
    checked += 1
    bad, empty_reason, (tn, to, tc) = t5_gate_tile(params, bbox, tid)
    n_nodes += tn
    n_objects += to
    n_connectors += tc
    for reason in bad:
        bad_tiles.append((tid, reason))
    if empty_reason is not None:
        empty_tiles.append((tid, empty_reason))
ok(not bad_tiles,
   "T5 65 块门禁（65 块中有 params.json %d 块，共 %d 节点、%d 对象、%d 连接器；"
   "0 节点合法空块 %d 个，逐块记原因；越界/门禁记录共 %d 条，失败时全量打印并写 JSON）"
   % (checked, n_nodes, n_objects, n_connectors, len(empty_tiles), len(bad_tiles)),
   bad_tiles)
if bad_tiles:
    # G-02：失败时输出全量明细（不只前 5 条），并写可追溯 JSON 给路径。
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_path = ROOT / "qa" / "tiles" / ("%s%s.json"
                                        % (config.T5_FAILURES_JSON_PREFIX, ts))
    out_path.write_text(json.dumps(
        {"generated_at": ts, "checked": checked, "n_nodes": n_nodes,
         "n_objects": n_objects, "n_connectors": n_connectors,
         "bad_tiles": [{"tile": tid, "reason": r} for tid, r in bad_tiles],
         "empty_tiles": [{"tile": tid, "reason": r} for tid, r in empty_tiles]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print("T5 failures JSON: %s" % out_path)
    for tid, reason in bad_tiles:
        print("  T5 FAIL %s :: %s" % (tid, reason))

# T6：门禁反例（GPT 第十一轮 P1-01/P1-02 要求；真实样本回归 + 变异反例）
# 变异只改内存深拷贝，不动 qa/tiles 真实文件。
_man_by_id = {t["tile_id"]: t["bbox_drawing"] for t in man["tiles"]}


def _load_params(tid):
    return json.loads((ROOT / "qa" / "tiles" / tid / "params.json")
                      .read_text(encoding="utf-8"))


def _mut(tid, fn):
    p = copy.deepcopy(_load_params(tid))
    fn(p)
    return p


def _set_step(p, step, status=None, evidence=None):
    for s in p["steps"]:
        if s["step"] == step:
            if status is not None:
                s["program_status"] = status
            if evidence is not None:
                s["program_evidence"] = evidence


def _del_step(p, step):
    p["steps"] = [s for s in p["steps"] if s["step"] != step]


_r0304_bbox = _man_by_id["T_r03_c04"]
_r0002_bbox = _man_by_id["T_r00_c02"]
_r0306_bbox = _man_by_id["T_r03_c06"]

# T6.1 任一块 S4 改为失败且节点>0 → T5 必须失败（P1-01 核心反例）。
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c04",
                                  lambda p: _set_step(p, "S4", status="失败")),
                             _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and _c[0] > 0 and any("S4" in r for r in _bad),
   "T6.1 S4改为失败且节点>0 必须 fail（变异样本节点数须>0，否则语义变味）",
   (_bad, _c))
# T6.2 真实样本回归：T_r00_c02 的 S4 失败是合法空块，须通过（P1-01 要求）。
_bad, _er, _c = t5_gate_tile(_load_params("T_r00_c02"), _r0002_bbox, "T_r00_c02")
ok(not _bad and _er is not None and "S4失败合法空块" in _er,
   "T6.2 真实 T_r00_c02（S4失败合法空块）须通过", (_bad, _er))
# T6.2b 真实样本回归：T_r03_c06 的 S4 完成但正式弧 0、节点 0，须通过。
_bad, _er, _c = t5_gate_tile(_load_params("T_r03_c06"), _r0306_bbox, "T_r03_c06")
ok(not _bad and _er is not None and "S4完成但正式弧0" in _er,
   "T6.2b 真实 T_r03_c06（S4完成但正式弧0）须通过", (_bad, _er))
# T6.3 连接器框越界反例 → 必须失败（P1-02）。
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: p["formal_topology"]["connectors"][0]["bbox_drawing"].__setitem__(2, 99999.0)),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("连接器" in r for r in _bad),
   "T6.3 连接器框越界 必须 fail", _bad)
# T6.4 状态改空、删步骤、必完成步骤改失败 → 必须失败。
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c04",
                                  lambda p: _set_step(p, "S4", status="")),
                             _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("状态空" in r for r in _bad),
   "T6.4a 步骤状态改空 必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c04",
                                  lambda p: _del_step(p, "S5b")),
                             _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("steps 缺" in r for r in _bad),
   "T6.4b 删 S5b 步骤 必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c04",
                                  lambda p: _set_step(p, "S1", status="失败")),
                             _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("S1" in r and "必须完成" in r for r in _bad),
   "T6.4c 必完成步骤 S1 改失败 必须 fail", _bad)
# T6.5 S2b 失败但走廊 px=0、节点>0 → 仍须失败（空块条件须同时满足节点 0）。
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: _set_step(p, "S2b", status="失败",
                        evidence="objects=93 连接器13 符号23 端口候选9 走廊px=0")),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("S2b" in r for r in _bad),
   "T6.5 S2b失败但节点>0 必须 fail", _bad)
# T6.6 S5+S6 失败但 OCR>0 → 须失败。
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c04",
                                  lambda p: _set_step(p, "S5+S6", status="失败")),
                             _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("S5+S6" in r for r in _bad),
   "T6.6 S5+S6失败但OCR>0 必须 fail", _bad)

# T6.7 P1-01（第十二轮）：重复步骤记录必须 fail，两种顺序都测；条件
# 步骤重复也 fail；畸形步骤记录给可追溯原因、不许异常中断。
def _dup_steps(p, step, first_status, second_status):
    base = [s for s in p["steps"] if s["step"] != step]
    ev = "正式弧0 候选弧0(过滤前0) anchors=0"
    p["steps"] = base + [
        {"step": step, "program_status": first_status, "program_evidence": ev},
        {"step": step, "program_status": second_status, "program_evidence": ev}]
    return p


_bad, _er, _c = t5_gate_tile(_mut("T_r03_c06",
                                  lambda p: _dup_steps(p, "S4", "失败", "完成")),
                             _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("重复" in r for r in _bad),
   "T6.7a S4失败在前、完成在后（重复）必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c06",
                                  lambda p: _dup_steps(p, "S4", "完成", "失败")),
                             _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("重复" in r for r in _bad),
   "T6.7b S4完成在前、失败在后（重复）必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut("T_r03_c06",
                                  lambda p: _dup_steps(p, "S4", "完成", "完成")),
                             _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("重复" in r for r in _bad),
   "T6.7c S4两条完成（重复）必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c06",
    lambda p: _dup_steps(p, "S2b", "完成", "完成")),
    _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("重复" in r for r in _bad),
   "T6.7d 条件步骤 S2b 重复必须 fail", _bad)
for _label, _rec in (
        ("缺 step 字段", {"program_status": "完成"}),
        ("空步骤名", {"step": "", "program_status": "完成"}),
        ("非字符串步骤名", {"step": 123, "program_status": "完成"})):
    _bad, _er, _c = t5_gate_tile(_mut(
        "T_r03_c06",
        lambda p, r=_rec: p["steps"].append(r)),
        _r0306_bbox, "T_r03_c06")
    ok(bool(_bad) and any("步骤名" in r for r in _bad),
       "T6.7e 畸形步骤记录（%s）必须 fail 且给原因" % _label, _bad)
# T6.8 P1-02（第十二轮）：正式弧 0、节点 0，但候选弧非零 → 必须 fail；
# segments 非空 → 必须 fail；T_r03_c06 真实样本仍通过见 T6.2b。
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c06",
    lambda p: _set_step(p, "S4", evidence="正式弧0 候选弧5(过滤前5) anchors=0")),
    _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("候选弧" in r for r in _bad),
   "T6.8a S4完成但候选弧5 必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S4", evidence="正式弧0 候选弧3(过滤前3) anchors=0")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("候选弧" in r for r in _bad),
   "T6.8b S4失败但候选弧3 必须 fail", _bad)
_seg = _load_params("T_r03_c04")["candidate_topology"]["segments"][0]
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c06",
    lambda p: p["candidate_topology"].__setitem__(
        "segments", [copy.deepcopy(_seg)])),
    _r0306_bbox, "T_r03_c06")
ok(bool(_bad) and any("segments" in r for r in _bad),
   "T6.8c S4完成、双弧为 0 但候选 segments 非空 必须 fail", _bad)
# T6.9 P2-01（第十二轮）：对象框缺失/空/长度错/反向框 → 必须 fail。
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: p["objects"][0].pop("bbox_drawing")),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("缺 bbox_drawing" in r for r in _bad),
   "T6.9a 对象删 bbox_drawing 必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: p["objects"][0].__setitem__("bbox_drawing", [])),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("缺 bbox_drawing" in r for r in _bad),
   "T6.9b 对象框空列表 必须 fail", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: p["objects"][0].__setitem__("bbox_drawing", [1.0, 2.0, 3.0])),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("长度错误" in r for r in _bad),
   "T6.9c 对象框长度 3 必须 fail", _bad)
_b0 = _load_params("T_r03_c04")["objects"][0]["bbox_drawing"]
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r03_c04",
    lambda p: p["objects"][0].__setitem__(
        "bbox_drawing", [_b0[2], _b0[1], _b0[0], _b0[3]])),
    _r0304_bbox, "T_r03_c04")
ok(bool(_bad) and any("反向框" in r for r in _bad),
   "T6.9d 对象框 x 反向 必须 fail", _bad)
# T6.9e 冷读 Y-1（第十二轮）：对象框 4 元非数值 → 必须记 fail，不得抛
# TypeError 中断整个 T5 门禁。
for _label, _box, _want in (
        ("字符串元素", ["a", "b", "c", "d"], "非数值"),
        ("None 元素", [None, None, None, None], "非数值"),
        ("NaN 元素", [float("nan"), 200.0, 27000.0, 250.0], "非数值"),
        # 超大 int 本身是合法数值（int 只判类型，不调 math.isfinite），
        # 但 x1=10**400 > x2 必为反向框；关键是不断言“非数值”，只断言
        # 门禁返回 fail 而不是抛 OverflowError 中断（复审 R-1）。
        ("超大 int 元素", [10 ** 400, 200.0, 27000.0, 250.0], "反向框")):
    _bad, _er, _c = t5_gate_tile(_mut(
        "T_r03_c04",
        lambda p, b=_box: p["objects"][0].__setitem__("bbox_drawing", b)),
        _r0304_bbox, "T_r03_c04")
    ok(bool(_bad) and any(_want in r for r in _bad),
       "T6.9e 对象框非数值（%s）必须 fail 且不中断门禁" % _label, _bad)
# T6.10 P2-02（第十二轮）：证据串畸形尾缀/重复字段/缺字段/负数 →
# 必须 fail-closed（解析不到），不得把数字前缀当合法零值。
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S2b", status="失败",
                        evidence="objects=8 连接器5 符号1 端口候选0 走廊px=0oops")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("无法解析" in r for r in _bad),
   "T6.10a 走廊px=0oops 必须 fail-closed", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S4", evidence="正式弧0x 候选弧0(过滤前0) anchors=0")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("无法解析" in r for r in _bad),
   "T6.10b 正式弧0x 必须 fail-closed", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S4", evidence="正式弧0 正式弧0 候选弧0(过滤前0) anchors=0")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("无法解析" in r for r in _bad),
   "T6.10c 正式弧字段重复 必须 fail-closed", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S4", evidence="anchors=0")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("无法解析" in r for r in _bad),
   "T6.10d S4 证据缺正式弧字段 必须 fail-closed", _bad)
_bad, _er, _c = t5_gate_tile(_mut(
    "T_r00_c02",
    lambda p: _set_step(p, "S2b", status="失败",
                        evidence="objects=8 连接器5 符号1 端口候选0 走廊px=-5")),
    _r0002_bbox, "T_r00_c02")
ok(bool(_bad) and any("无法解析" in r for r in _bad),
   "T6.10e 走廊px=-5 必须 fail-closed", _bad)

failed = [n for n, p in PASS if not p]
print("== %d/%d passed ==" % (len(PASS) - len(failed), len(PASS)))
sys.exit(1 if failed else 0)
