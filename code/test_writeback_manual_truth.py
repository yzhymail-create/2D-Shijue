# -*- coding: utf-8 -*-
"""人工真值写回回归测试（GPT 第十六轮 F16-01 + F16-03，2026-12-12）。

直接只读导入写回模块，区分历史 Gimi 基线 WRITEBACK（11/10/1）与
用户后续裁定覆盖层 USER_RULING_OVERLAY（CG008 2026-12-15 拍板
改判重复观测），逐组以 effective_truth() 核对 v1 证据 JSON 当前
manual_truth：22 组 ID、当前计数（合法连接 11 / 重复观测 11）、
winner、duplicate_ces、per_ce、confidence、review_model、
review_round，并核对 CG008 *_revoked 审计字段保留历史原值。

另含 F16-03 故障注入：对临时副本目录做 build_writeback，中途任一组
校验失败时不写任何文件（对比注入前后全部文件哈希），且正常两阶段
落盘可重放、幂等。

只读真实 v1 目录：不调用写回 main，不写真实 JSON，不依赖外部服务。

转录正确性说明（GPT 第十六轮双查 G-1/中-3）：本测试只保“WRITEBACK 映射
与已写回 JSON 落盘一致”，不保“映射相对源标注报告无转录错”——两边一致
改错抓不到。转录正确性由独立冷读程序化比对标注原文背书（22 组 verdict /
winner / per_ce / confidence 0 偏差，见 docs/自家冷读_GPT第十六轮处置_20261212.md
§2.1），不在本测试内重复解析标注 md。

运行：~/workspace/.py312/python/bin/python3.12 code/test_writeback_manual_truth.py
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。）
"""
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

import writeback_manual_truth_20261212 as wb

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


V1_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
WB = wb.WRITEBACK
ALLOWED_VERDICTS = {"合法连接", "重复观测", "无法判断"}


def load_jsons(v1_dir):
    out = {}
    for i in range(1, 23):
        gid = "CG%03d" % i
        out[gid] = json.loads(
            (Path(v1_dir) / ("%s_evidence.json" % gid)).read_text(
                encoding="utf-8"))
    return out


def dir_hashes(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(d).glob("CG*_evidence.json"))}


# --- 1. 组 ID 与 verdict 计数 ---
data = load_jsons(V1_DIR)
check("1a 22 组 ID 为 CG001–CG022", sorted(data) == sorted(WB)
      and sorted(data) == ["CG%03d" % i for i in range(1, 23)])
counts = {}
for gid, j in data.items():
    counts[j["manual_truth"]["verdict"]] = \
        counts.get(j["manual_truth"]["verdict"], 0) + 1
check("1b 当前组级 verdict 计数 11/11（合法连接/重复观测，CG008 用户裁定后无无法判断）",
      counts == {"合法连接": 11, "重复观测": 11})
check("1c 历史基线计数 11/10/1 且 effective 计数与 JSON 一致",
      {v: sum(1 for t in WB.values() if t[0] == v) for v in ALLOWED_VERDICTS}
      == {"合法连接": 11, "重复观测": 10, "无法判断": 1}
      and {v: sum(1 for g in WB
                  if wb.effective_truth(g)["verdict"] == v)
           for v in ("合法连接", "重复观测")} == counts)

# --- 2. 逐组全字段核对：winner / duplicate_ces / per_ce / confidence / review_model / review_round ---
bad = []
for gid in sorted(WB):
    _eff = wb.effective_truth(gid)
    verdict, winner, dups, conf, model, rnd, per_ce, note = (
        _eff["verdict"], _eff["winner_ce"], _eff["duplicate_ces"],
        _eff["confidence"], _eff["review_model"], _eff["review_round"],
        _eff["per_ce"], _eff["note"])
    mt = data[gid]["manual_truth"]
    if mt.get("verdict") != verdict:
        bad.append("%s verdict %r != %r" % (gid, mt.get("verdict"), verdict))
    if mt.get("winner_ce") != winner:
        bad.append("%s winner_ce %r != %r" % (gid, mt.get("winner_ce"), winner))
    if mt.get("duplicate_ces") != list(dups):
        bad.append("%s duplicate_ces %r != %r"
                   % (gid, mt.get("duplicate_ces"), list(dups)))
    if mt.get("per_ce") != dict(per_ce):
        bad.append("%s per_ce 与映射不一致" % gid)
    if mt.get("confidence") != conf:
        bad.append("%s confidence %r != %r" % (gid, mt.get("confidence"), conf))
    if mt.get("review_model") != model:
        bad.append("%s review_model %r != %r" % (gid, mt.get("review_model"), model))
    if mt.get("review_round") != rnd:
        bad.append("%s review_round %r != %r" % (gid, mt.get("review_round"), rnd))
    if not isinstance(mt.get("note"), str) or not mt["note"]:
        bad.append("%s note 缺失" % gid)
check("2a 22 组逐组全字段与 effective（基线+覆盖层）一致（verdict/winner/dups/per_ce/conf/model/round/note）",
      not bad)
for b in bad[:10]:
    print("  BAD: " + b)

# --- 3. 每组结构不变式 ---
bad = []
for gid in sorted(WB):
    _eff = wb.effective_truth(gid)
    verdict, winner, dups, per_ce = (_eff["verdict"], _eff["winner_ce"],
                                     _eff["duplicate_ces"], _eff["per_ce"])
    ce_ids = [c["continuation_id"] for c in data[gid]["continuation_edges"]]
    if set(per_ce) != set(ce_ids):
        bad.append("%s per_ce 键集合与 CE 清单不一致" % gid)
    if verdict == "合法连接":
        if winner is None or per_ce.get(winner) != "胜者":
            bad.append("%s 合法连接组 winner 不是唯一胜者" % gid)
        if any(v != "非胜者" for k, v in per_ce.items() if k != winner):
            bad.append("%s 合法连接组非 winner 不全是非胜者" % gid)
        if dups:
            bad.append("%s 合法连接组 duplicate_ces 应为空" % gid)
    if verdict == "重复观测":
        if winner is not None or not dups:
            bad.append("%s 重复观测组 winner 应为 null 且 duplicate_ces 非空" % gid)
        if any(d not in ce_ids for d in dups):
            bad.append("%s duplicate_ces 有 CE 不在清单内" % gid)
    if verdict == "无法判断":
        if winner is not None or dups:
            bad.append("%s 无法判断组不得伪造胜者/重复" % gid)
check("3a 每组结构不变式全通过（winner 唯一性 / 重复观测无胜者且有重复 / 无法判断无胜者）",
      not bad)
for b in bad[:10]:
    print("  BAD: " + b)

# --- 4. 边界案例 ---
mt10 = data["CG010"]["manual_truth"]
check("4a CG010：重复观测、winner 为 null、duplicate_ces 为 CE093/CE095/CE097、per_ce 全非胜者",
      mt10["verdict"] == "重复观测" and mt10["winner_ce"] is None
      and mt10["duplicate_ces"] == ["CE093", "CE095", "CE097"]
      and mt10["per_ce"] == {"CE093": "非胜者", "CE095": "非胜者",
                             "CE097": "非胜者"})
check("4b CG010：旧“同一多分支节点 + CE095 胜者”已作废（note 写明推翻、model 为 hydrogen）",
      "推翻" in mt10["note"] and "作废" in mt10["note"]
      and mt10["review_model"] == "gemini-4-hydrogen")
mt11 = data["CG011"]["manual_truth"]
check("4c CG011 CE095：在 duplicate_ces 里、per_ce 记“非胜者”（两字段语义不同，不冲突）",
      "CE095" in mt11["duplicate_ces"]
      and mt11["per_ce"]["CE095"] == "非胜者")
mt08 = data["CG008"]["manual_truth"]
check("4d CG008 当前（用户裁定覆盖层）：重复观测、winner 为 null、duplicate_ces CE064/CE065、per_ce 两条全“无法判断”（三值契约，无法二选一）、confidence 高、annotator 用户拍板",
      mt08["verdict"] == "重复观测" and mt08["winner_ce"] is None
      and mt08["duplicate_ces"] == ["CE064", "CE065"]
      and mt08["per_ce"] == {"CE064": "无法判断", "CE065": "无法判断"}
      and mt08["confidence"] == "高"
      and mt08["annotator"] == "用户拍板（2026-12-15）")
check("4e CG008 当前 note 写明用户裁定（一条线 N15→IP81、长度 100）",
      "N15→IP81" in mt08["note"] and "长度 100" in mt08["note"])
check("4h CG008 历史原值审计字段保留（verdict_revoked 无法判断、per_ce_revoked 全无法判断、annotator_revoked Gimi、note_revoked 写明缺的证据）",
      mt08.get("verdict_revoked") == "无法判断"
      and mt08.get("per_ce_revoked") == {"CE064": "无法判断",
                                         "CE065": "无法判断"}
      and mt08.get("annotator_revoked") == "Gimi（Gemini）"
      and "更大范围" in mt08.get("note_revoked", "")
      and "走向" in mt08.get("note_revoked", "")
      and WB["CG008"][0] == "无法判断")
try:
    wb.effective_truth("CG008", overlay={"CG008": {
        "verdict": "重复观测", "winner_ce": None,
        "duplicate_ces": ["CE064", "CE065"], "confidence": "高",
        "per_ce": {"CE064": "重复观测", "CE065": "重复观测"},
        "annotator": "x", "annotated_at": "2026-12-15", "note": "x"}})
    check("4i overlay per_ce 值域外（重复观测）时 effective_truth 必须失败", False)
except ValueError:
    check("4i overlay per_ce 值域外（重复观测）时 effective_truth 必须失败", True)
mt21 = data["CG021"]["manual_truth"]
check("4f CG021：重复观测、confidence 高、review_model 为 hydrogen（2026-12-13 最终确认）",
      mt21["verdict"] == "重复观测" and mt21["confidence"] == "高"
      and mt21["review_model"] == "gemini-4-hydrogen"
      and mt21["review_round"] == "hydrogen 最终确认（2026-12-13）")
check("4g CG021：note 写明 hydrogen 2026-12-13 最终确认、置信度由中升为高、保留 429 历史",
      "hydrogen 最终确认" in mt21["note"] and "2026-12-13" in mt21["note"]
      and "由中升为高" in mt21["note"] and "429" in mt21["note"]
      and "待 hydrogen 最终确认" not in mt21["note"])

# --- 5. F16-03 故障注入：中途校验失败不留半套结果 ---
tmp = Path(tempfile.mkdtemp(prefix="wb_fault_"))
try:
    shutil.copytree(V1_DIR, tmp / "v1")
    before = dir_hashes(tmp / "v1")
    # 注入 1：把 CG018 的 manual_truth 改成另一个非默认值，build 应在 CG018 处拒绝
    bad_data = json.loads((tmp / "v1" / "CG018_evidence.json").read_text(
        encoding="utf-8"))
    bad_data["manual_truth"]["verdict"] = "重复观测"  # 与真实“合法连接”不同
    (tmp / "v1" / "CG018_evidence.json").write_text(
        json.dumps(bad_data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        wb.build_writeback(tmp / "v1", wb.WRITEBACK)
        check("5a 注入已有非默认真值时 build 拒绝", False)
    except SystemExit:
        check("5a 注入已有非默认真值时 build 拒绝", True)
    # 5b：除被注入的 CG018 外，其余 21 个文件哈希不变
    after = dir_hashes(tmp / "v1")
    others_unchanged = all(after[g] == before[g] for g in before
                           if g != "CG018_evidence.json")
    check("5b 除被注入的 CG018 外，其余 21 个文件哈希不变", others_unchanged)

    # 注入 2：per_ce 与 CE 清单不一致，build 应在校验阶段抛错、零写入
    tmp2 = Path(tempfile.mkdtemp(prefix="wb_fault2_"))
    shutil.copytree(V1_DIR, tmp2 / "v1")
    before2 = dir_hashes(tmp2 / "v1")
    wb2 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb2["CG001"])
    v[6] = {"CE003": "胜者"}  # 删掉 CE005，per_ce 与清单不一致
    wb2["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp2 / "v1", wb2)
        check("5c 注入 per_ce 与清单不一致时 build 抛错", False)
    except ValueError:
        check("5c 注入 per_ce 与清单不一致时 build 抛错", True)
    check("5d 注入失败后目录全部文件哈希不变（零写入）",
          dir_hashes(tmp2 / "v1") == before2)
    shutil.rmtree(tmp2, ignore_errors=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- 5e–5k. 口径注入：坏 verdict / 坏 confidence / 空 note-model ---
tmp4 = Path(tempfile.mkdtemp(prefix="wb_fault3_"))
try:
    shutil.copytree(V1_DIR, tmp4 / "v1")
    for i in range(1, 23):
        gid = "CG%03d" % i
        p = tmp4 / "v1" / ("%s_evidence.json" % gid)
        d = json.loads(p.read_text(encoding="utf-8"))
        d["manual_truth"] = {"verdict": "未标注",
                             "options": d["manual_truth"]["options"]}
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    before4 = dir_hashes(tmp4 / "v1")
    wb3 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb3["CG010"])
    v[0] = "同一多分支节点"  # options 内有该值，但写回不允许
    wb3["CG010"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb3)
        check("5e verdict 为 options 内但写回不允许的值时 build 拒绝", False)
    except ValueError:
        check("5e verdict 为 options 内但写回不允许的值时 build 拒绝", True)
    wb3b = copy.deepcopy(wb.WRITEBACK)
    v = list(wb3b["CG010"])
    v[0] = "错误连接"  # 同为 options 内、写回不允许的值
    wb3b["CG010"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb3b)
        check("5e2 verdict 为“错误连接”时 build 拒绝", False)
    except ValueError:
        check("5e2 verdict 为“错误连接”时 build 拒绝", True)
    check("5f 坏 verdict 注入后目录全部文件哈希不变",
          dir_hashes(tmp4 / "v1") == before4)
    wb4 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb4["CG001"])
    v[3] = "超高"
    wb4["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb4)
        check("5g confidence 不在高/中/低内时 build 拒绝", False)
    except ValueError:
        check("5g confidence 不在高/中/低内时 build 拒绝", True)
    wb5 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb5["CG001"])
    v[7] = ""
    wb5["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb5)
        check("5h note 为空串时 build 拒绝", False)
    except ValueError:
        check("5h note 为空串时 build 拒绝", True)
    wb6 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb6["CG012"])
    v[6] = {"CE096": "胜者", "CE100": "无法判断", "CE104": "非胜者"}
    wb6["CG012"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb6)
        check("5i 重复观测组 per_ce 含胜者时 build 拒绝", False)
    except ValueError:
        check("5i 重复观测组 per_ce 含胜者时 build 拒绝", True)
    wb7 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb7["CG001"])
    v[4] = ""
    wb7["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb7)
        check("5j review_model 为空串时 build 拒绝", False)
    except ValueError:
        check("5j review_model 为空串时 build 拒绝", True)
    wb8 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb8["CG001"])
    v[5] = ""
    wb8["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb8)
        check("5k review_round 为空串时 build 拒绝", False)
    except ValueError:
        check("5k review_round 为空串时 build 拒绝", True)
    wb9 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb9["CG001"])
    v[6] = {"CE003": ["胜者"], "CE005": "非胜者"}
    wb9["CG001"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb9)
        check("5l per_ce 值为列表（不可哈希）时 build 拒绝、不崩溃", False)
    except ValueError:
        check("5l per_ce 值为列表（不可哈希）时 build 拒绝、不崩溃", True)
    wb10 = copy.deepcopy(wb.WRITEBACK)
    v = list(wb10["CG012"])
    v[2] = ["CE096", ["CE100"]]
    wb10["CG012"] = tuple(v)
    try:
        wb.build_writeback(tmp4 / "v1", wb10)
        check("5m duplicate_ces 元素为列表（不可哈希）时 build 拒绝、不崩溃",
              False)
    except ValueError:
        check("5m duplicate_ces 元素为列表（不可哈希）时 build 拒绝、不崩溃",
              True)
finally:
    shutil.rmtree(tmp4, ignore_errors=True)

# --- 5n. python -O 下校验仍生效（assert 已全部换成显式 raise）---
tmp5 = Path(tempfile.mkdtemp(prefix="wb_opt_"))
try:
    driver = tmp5 / "driver_O.py"
    driver.write_text(
        "import copy, sys\n"
        "sys.path.insert(0, %r)\n"
        "import writeback_manual_truth_20261212 as wb\n"
        "wb2 = copy.deepcopy(wb.WRITEBACK)\n"
        "v = list(wb2['CG001'])\n"
        "v[6] = {'CE003': '胜者'}\n"
        "wb2['CG001'] = tuple(v)\n"
        "try:\n"
        "    wb.build_writeback(%r, wb2)\n"
        "    print('NOT_REJECTED')\n"
        "except ValueError as e:\n"
        "    print('REJECTED: ' + str(e))\n"
        % (str(_CODE_DIR), str(V1_DIR)), encoding="utf-8")
    import subprocess
    r = subprocess.run(
        [sys.executable, "-O", str(driver)],
        capture_output=True, text=True, timeout=120)
    check("5n python -O 下坏映射 build 仍拒绝（非 assert 校验）",
          "REJECTED" in r.stdout and "NOT_REJECTED" not in r.stdout)
finally:
    shutil.rmtree(tmp5, ignore_errors=True)

# --- 6. 两阶段正常落盘：临时副本可重放、幂等 ---
tmp3 = Path(tempfile.mkdtemp(prefix="wb_apply_"))
try:
    shutil.copytree(V1_DIR, tmp3 / "v1")
    # 先把全部 manual_truth 还原为“未标注”，模拟首次写回
    before_apply = {}
    for i in range(1, 23):
        gid = "CG%03d" % i
        p = tmp3 / "v1" / ("%s_evidence.json" % gid)
        d = json.loads(p.read_text(encoding="utf-8"))
        before_apply[gid] = copy.deepcopy(d)
        d["manual_truth"] = {"verdict": "未标注",
                             "options": d["manual_truth"]["options"]}
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    try:
        built, skipped = wb.build_writeback(tmp3 / "v1", wb.WRITEBACK)
    except Exception as exc:
        check("6a 未标注副本：build 产出 22 组待写内容、跳过 0 组", False)
        print("  build 异常中止：%r" % (exc,))
        built, skipped = {}, None
    if skipped is not None:
        check("6a 未标注副本：build 产出 22 组待写内容、跳过 0 组",
              len(built) == 22 and skipped == [])
        wb.apply_writeback(built)
        after = load_jsons(tmp3 / "v1")
        ok = True
        for g in WB:
            mt = after[g]["manual_truth"]
            verdict, winner, dups, conf, model, rnd, per_ce, note = WB[g]
            if not (mt["verdict"] == verdict
                    and mt["winner_ce"] == winner
                    and mt["duplicate_ces"] == list(dups)
                    and mt["per_ce"] == dict(per_ce)
                    and mt["confidence"] == conf
                    and mt["review_model"] == model
                    and mt["review_round"] == rnd
                    and mt["note"] == note
                    and mt["annotator"] == wb.ANNOTATOR
                    and mt["annotated_at"] == wb.ANNOTATED_AT):
                ok = False
            rest_before = {k: v for k, v in before_apply[g].items()
                           if k != "manual_truth"}
            rest_after = {k: v for k, v in after[g].items()
                          if k != "manual_truth"}
            if rest_before != rest_after:
                ok = False
        check("6b apply 后 22 组 manual_truth 全字段与映射一致、其余字段未变动",
              ok)
        built2, skipped2 = wb.build_writeback(tmp3 / "v1", wb.WRITEBACK)
        check("6c 二次 build：0 组改动、22 组跳过（幂等）",
              built2 == {} and len(skipped2) == 22)
        leftovers = list((tmp3 / "v1").glob("*.tmp")) + list(
            (tmp3 / "v1").glob("*.bak"))
        check("6d 落盘后无临时文件/备份残留", leftovers == [])
        modes_ok = all(
            (tmp3 / "v1" / ("%s_evidence.json" % g)).stat().st_mode & 0o777
            == (V1_DIR / ("%s_evidence.json" % g)).stat().st_mode & 0o777
            for g in WB)
        check("6e apply 后文件权限与原文件一致（不被 mkstemp 改写为 0600）",
              modes_ok)
finally:
    shutil.rmtree(tmp3, ignore_errors=True)

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
for n in fails:
    print("FAILED: " + n)
sys.exit(1 if fails else 0)
