# -*- coding: utf-8 -*-
"""Q3/Q4 定版口径测试（用户 2026-12-06 18:11 看图答，需求 v10）。

覆盖：Q3 验收区唯一定义与未冻真值状态；Q4 中文分类
（FUNCNAME/TECHREQ）与功能名绑定判据（唯一绑/太远/相近/冲突/
低置信）；tileA 真实 OCR 回归（4 个功能名绑对、2 个非功能
中文不绑）。只验口径，不跑 T_r03_c04 验收（冻真值是下一步）。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bind as bind1
import bind2
import config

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


# ---- T1 Q3/Q4 config 口径 ----
check("T1.1 验收区=T_r03_c04（唯一定义）",
      config.ACCEPTANCE_TILE_ID == "T_r03_c04")
check("T1.2 验收区真值未冻结（本轮不冻）",
      config.ACCEPTANCE_TRUTH_FROZEN is False)
check("T1.3 Q4 功能名提取开/技术要求提取关",
      config.SEM_Q4_FUNCTION_NAME_EXTRACT is True
      and config.SEM_Q4_TECH_REQ_EXTRACT is False)

# ---- T2 中文分类 ----
check("T2.1 组合仪表→FUNCNAME",
      bind1.classify("组合仪表") == ("FUNCNAME", "组合仪表"))
check("T2.2 前排USB充电模块→FUNCNAME（混排保留原文）",
      bind1.classify("前排USB充电模块") == ("FUNCNAME", "前排USB充电模块"))
check("T2.3 技术要求→TECHREQ",
      bind1.classify("技术要求：")[0] == "TECHREQ")
check("T2.4 未注公差按GB/T→TECHREQ",
      bind1.classify("未注公差按GB/T 1804-m")[0] == "TECHREQ")
check("T2.5 编号分类不变（IP83/C01/205）",
      bind1.classify("IP83") == ("IP", "IP83")
      and bind1.classify("C01") == ("C", "C01")
      and bind1.classify("205") == ("INT", "205"))
check("T2.6 纯英文非编号仍 OTHER",
      bind1.classify("INSTRUMENT")[0] == "OTHER")


def _item(text, cx, cy, conf=0.99):
    cat, norm = bind1.classify(text)
    # 合成 OCR 框：宽≈每字 30px、高 36px，中心 (cx, cy)
    w = max(len(text), 1) * 30.0
    return {"text": text, "category": cat, "normalized": norm,
            "cx": cx, "cy": cy, "confidence": conf,
            "aabb": [cx - w / 2, cy - 18, cx + w / 2, cy + 18],
            "low_conf": conf < config.OCR_CONF_MIN}


# ---- T3 功能名绑定判据（合成）----
# 唯一：功能名距 IP80 100px，第二近 IP21 400px（>=1.5倍）
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("IP21", 500, 0),
    _item("组合仪表", 100, 0)])
check("T3.1 唯一候选绑对", bound.get("IP80", {}).get("text") == "组合仪表"
      and not pend, str((bound, pend)))

# 太远：距最近 IP 300px > 250 上限
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("组合仪表", 300, 0)])
check("T3.2 太远不绑+pending", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_unbound", str((bound, pend)))

# 相近：距 IP80 100px、IP21 120px（<1.5倍）不唯一
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("IP21", 220, 0),
    _item("组合仪表", 100, 0)])
check("T3.3 两 IP 相近不绑", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_unbound", str((bound, pend)))

# 冲突：同 IP 两个功能名候选
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("组合仪表", 100, 0),
    _item("仪表电器盒", 0, 120)])
check("T3.4 同 IP 多候选冲突不绑", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_conflict", str((bound, pend)))

# 低置信功能名不参与；低置信 IP 标签不作锚
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("组合仪表", 100, 0, conf=0.10)])
check("T3.5 低置信功能名不绑", not bound and not pend, str((bound, pend)))

# TECHREQ 永不绑（classify 已分开，函数内无此类别）
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("技术要求", 50, 0)])
check("T3.6 技术要求不提取", not bound and not pend, str((bound, pend)))

# 同一印刷文字重复读合并：全名+局部读+误读碎片（中心距近）→ 取最长
bound, pend = bind2._bind_function_names([
    _item("IP23", 1400, 1700), _item("电子助力转向B", 1419, 1798),
    _item("电子助力", 1366, 1798), _item("专向B", 1491, 1797)])
check("T3.7 同行碎片合并取最长+留痕",
      bound.get("IP23", {}).get("text") == "电子助力转向B"
      and len(pend) == 1
      and pend[0]["kind"] == "function_name_merged_fragments",
      str((bound, pend)))

# 单汉字碎片不归 FUNCNAME
check("T3.8 单汉字碎片归 OTHER",
      bind1.classify("忆")[0] == "OTHER" and bind1.classify("表")[0] == "OTHER")

# ---- T5 双审反例（2026-12-06 自家冷读 C1/C2/C4/C5 + 尺度/锚）----
# C1：非功能标注词距 IP 100px 也不绑（标注词排除）
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0), _item("出线方向", 100, 0)])
check("T5.1 出线方向近 IP 不绑", not bound and not pend, str((bound, pend)))

# C2：不含原四词的技术要求行归 TECHREQ 不绑
check("T5.2 线束包覆采用波纹管→TECHREQ",
      bind1.classify("线束包覆采用波纹管")[0] == "TECHREQ")

# C4：包含关系但中心距 340px（>120）不合并 → 冲突不绑
# （两候选都在绑定半径内：距 IP 100/240px，互距 340px）
bound, pend = bind2._bind_function_names([
    _item("IP80", 200, 0), _item("组合仪表", 100, 0),
    _item("仪表", 440, 0)])
check("T5.3 包含但远距不合并", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_conflict", str((bound, pend)))

# C5：表格区内中文不绑（table_rects 排除）
bound, pend = bind2._bind_function_names(
    [_item("IP80", 0, 0), _item("组合仪表", 100, 0)],
    table_rects=[(50, -50, 200, 100)])
check("T5.4 表格区内不绑", not bound and not pend, str((bound, pend)))

# 尺度：scale=0.5（4px/unit）时 200px > 250×0.5 不绑
bound, pend = bind2._bind_function_names(
    [_item("IP80", 0, 0), _item("组合仪表", 200, 0)], scale=0.5)
check("T5.5 阈值按尺度缩放", not bound and len(pend) == 1, str((bound, pend)))

# 低置信 IP 标签不作锚
bound, pend = bind2._bind_function_names([
    _item("IP80", 0, 0, conf=0.10), _item("组合仪表", 100, 0)])
check("T5.6 低置信 IP 不作锚", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_unbound", str((bound, pend)))

# 复审 R1：两不同真名同行 100px（框不交叠）→ 冲突不绑，不合并
bound, pend = bind2._bind_function_names([
    _item("IP80", 150, 100), _item("组合仪表", 100, 0),
    _item("仪表电器盒", 200, 0)])
check("T5.7 同行两真名不合并", not bound and len(pend) == 1
      and pend[0]["kind"] == "function_name_conflict", str((bound, pend)))

# 复审 R5b：三真名同行链式相邻 100px（首尾 200px）→ 不全并，冲突
bound, pend = bind2._bind_function_names([
    _item("IP80", 200, 100), _item("组合仪表", 100, 0),
    _item("仪表电器盒", 200, 0), _item("电子助力转向", 300, 0)])
check("T5.8 链式三名不全并", not bound
      and any(p["kind"] == "function_name_conflict" for p in pend),
      str((bound, pend)))

# ---- T4 tileA 真实 OCR 回归（2026-12-06 实测距离口径）----
# 依赖文件随本轮入仓（qa/work_tileA/ocr_7_20261202_075222.json，
# tileA 第 7 轮 OCR 原始输出）；缺失时明确 SKIP 不静默 PASS。
ocr_path = (Path(__file__).resolve().parent.parent
            / "qa" / "work_tileA" / "ocr_7_20261202_075222.json")
if not ocr_path.is_file():
    print("SKIP T4 真实 OCR 回归：依赖文件缺失", ocr_path)
    print(f"\n{PASS} PASS / {FAIL} FAIL (T4 skipped)")
    sys.exit(1 if FAIL else 0)
items = json.loads(ocr_path.read_text(encoding="utf-8"))
classified = []
for it in items:
    cat, norm = bind1.classify(it["text"])
    classified.append({**it, "category": cat, "normalized": norm,
                       "low_conf": it["confidence"] < config.OCR_CONF_MIN})
bound, pend = bind2._bind_function_names(classified)
expect = {"IP80": "组合仪表", "IP83": "功能安全仪表显示屏供电",
          "IP21": "仪表电器盒", "IP23": "电子助力转向B",
          "IP65": "短路器"}
got = {k: v["text"] for k, v in bound.items()}
check("T4.1 tileA 功能名绑对（碎片合并后）", got == expect, str(got))
check("T4.3 单汉字碎片未绑（IP76 无功能名）", "IP76" not in got, str(got))
bound_texts = {v["text"] for v in bound.values()}
check("T4.2 非功能中文不绑（尺寸测量点/出线方向归 OTHER 排除）",
      "尺寸测量点" not in bound_texts and "出线方向" not in bound_texts
      and bind1.classify("尺寸测量点")[0] == "OTHER"
      and bind1.classify("出线方向")[0] == "OTHER",
      str(bound_texts))

print(f"\n{PASS} PASS / {FAIL} FAIL")
sys.exit(1 if FAIL else 0)
