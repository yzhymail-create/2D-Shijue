# -*- coding: utf-8 -*-
"""manifest 真值质量门测试（GPT 第十六轮 F16-02，2026-12-12）。

测 `make_evidence_manifest.check_truth_gates`：v1 强制 22/22 有 manual_truth、
verdict 在允许值内且不得残留“未标注”、组级分类总数与 11/10/1 预期一致、
winner/duplicate_ces/per_ce 基本不变式；v2 22 组均为预期状态“未标注”。

另含全量真实数据回归：读 v1/v2 全部 22 组 JSON，清点后真值门 0 问题。

运行：~/workspace/.py312/python/bin/python3.12 code/test_evidence_manifest_truth_gate.py
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。）
"""
import json
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

import make_evidence_manifest as mem

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def entry(verdict, ce_ids, winner=None, dups=None, per_ce=None):
    return {"manual_truth_verdict": verdict, "ce_ids": list(ce_ids),
            "manual_truth_winner_ce": winner,
            "manual_truth_duplicate_ces": list(dups or []),
            "manual_truth_per_ce": dict(per_ce or {})}


def valid_v1():
    v1 = {}
    for i in range(1, 12):
        v1["CG%03d" % i] = entry("合法连接", ["CE001", "CE002"], "CE001", [],
                                 {"CE001": "胜者", "CE002": "非胜者"})
    for i in range(12, 22):
        v1["CG%03d" % i] = entry("重复观测", ["CE001", "CE002"], None,
                                 ["CE001", "CE002"],
                                 {"CE001": "无法判断", "CE002": "无法判断"})
    v1["CG022"] = entry("无法判断", ["CE001", "CE002"], None, [],
                        {"CE001": "无法判断", "CE002": "无法判断"})
    return v1


def valid_v2():
    return {("CG%03d" % i): entry("未标注", ["CE001"])
            for i in range(1, 23)}


# --- 1. 有效数据 0 问题 ---
check("1a 有效 v1（11/10/1）+ 有效 v2（22 未标注）：真值门 0 问题",
      mem.check_truth_gates(valid_v1(), valid_v2()) == [])

# --- 2. v1 缺 manual_truth ---
v1 = valid_v1()
v1["CG001"]["manual_truth_verdict"] = None
p = mem.check_truth_gates(v1, valid_v2())
check("2a v1 某组缺 manual_truth 时报问题", any("CG001" in x and "缺" in x for x in p))

# --- 3. v1 verdict 非法 ---
v1 = valid_v1()
v1["CG002"]["manual_truth_verdict"] = "多分支节点"
p = mem.check_truth_gates(v1, valid_v2())
check("3a v1 verdict 非法时报问题", any("CG002" in x and "非法" in x for x in p))

# --- 4. v1 残留未标注 ---
v1 = valid_v1()
v1["CG003"]["manual_truth_verdict"] = "未标注"
p = mem.check_truth_gates(v1, valid_v2())
check("4a v1 残留未标注时报问题", any("CG003" in x and "未标注" in x for x in p))

# --- 5. v1 分类总数与预期不一致 ---
v1 = valid_v1()
v1["CG004"]["manual_truth_verdict"] = "重复观测"
v1["CG004"]["manual_truth_winner_ce"] = None
v1["CG004"]["manual_truth_duplicate_ces"] = ["CE001", "CE002"]
v1["CG004"]["manual_truth_per_ce"] = {"CE001": "无法判断",
                                       "CE002": "无法判断"}
p = mem.check_truth_gates(v1, valid_v2())
check("5a v1 分类总数 10/11/1 与预期 11/10/1 不一致时报问题",
      any("分类总数" in x for x in p))

# --- 6. winner/duplicate_ces/per_ce 不变式 ---
v1 = valid_v1()
v1["CG005"]["manual_truth_per_ce"] = {"CE001": "胜者", "CE002": "胜者"}
p = mem.check_truth_gates(v1, valid_v2())
check("6a 合法连接组非 winner 出现胜者时报问题",
      any("CG005" in x for x in p))
v1 = valid_v1()
v1["CG012"]["manual_truth_winner_ce"] = "CE001"
p = mem.check_truth_gates(v1, valid_v2())
check("6b 重复观测组出现 winner 时报问题", any("CG012" in x for x in p))
v1 = valid_v1()
v1["CG013"]["manual_truth_duplicate_ces"] = []
p = mem.check_truth_gates(v1, valid_v2())
check("6c 重复观测组 duplicate_ces 为空时报问题",
      any("CG013" in x for x in p))
v1 = valid_v1()
v1["CG022"]["manual_truth_winner_ce"] = "CE001"
p = mem.check_truth_gates(v1, valid_v2())
check("6d 无法判断组出现 winner 时报问题", any("CG022" in x for x in p))
v1 = valid_v1()
v1["CG006"]["manual_truth_per_ce"] = {"CE001": "无法判断"}
p = mem.check_truth_gates(v1, valid_v2())
check("6e per_ce 键集合与 CE 清单不一致时报问题",
      any("CG006" in x for x in p))

# --- 7. v2 不是预期未标注状态 ---
v2 = valid_v2()
v2["CG001"]["manual_truth_verdict"] = "合法连接"
p = mem.check_truth_gates(valid_v1(), v2)
check("7a v2 出现已标注组时报问题（v2 预期状态为未标注，不与 v1 混算）",
      any("CG001" in x and "v2" in x for x in p))

# --- 8. 全量真实数据回归 ---
v1 = mem.inventory_cards(mem.V1_DIR)
v2 = mem.inventory_cards(mem.V2_DIR)
p = mem.check_truth_gates(v1, v2)
check("8a 全量真实数据：v1 11/10/1 + v2 22 未标注，真值门 0 问题",
      p == [])
for x in p[:10]:
    print("  PROBLEM: " + x)

# --- 9. 门新增漏检项（GPT 第十六轮双查 Y-1/Y-2/中-1/低-3）---
v1 = valid_v1()
v1["CG012"]["manual_truth_per_ce"] = {"CE001": "胜者", "CE002": "无法判断"}
p = mem.check_truth_gates(v1, valid_v2())
check("9a 重复观测组 per_ce 含胜者时报问题", any("CG012" in x for x in p))
v1 = valid_v1()
v1["CG022"]["manual_truth_per_ce"] = {"CE001": "胜者", "CE002": "无法判断"}
p = mem.check_truth_gates(v1, valid_v2())
check("9b 无法判断组 per_ce 含胜者时报问题", any("CG022" in x for x in p))
v1 = valid_v1()
v1["CG012"]["manual_truth_per_ce"] = {"CE001": "胡说", "CE002": "无法判断"}
p = mem.check_truth_gates(v1, valid_v2())
check("9c per_ce 含值域外取值时报问题", any("CG012" in x for x in p))
v1 = valid_v1()
v1["CG012"]["manual_truth_duplicate_ces"] = ["CE001", "CE999"]
p = mem.check_truth_gates(v1, valid_v2())
check("9d duplicate_ces 含组外 CE 时报问题", any("CG012" in x for x in p))
v1 = valid_v1()
v1["CG012"]["manual_truth_duplicate_ces"] = ["CE001", "CE001"]
p = mem.check_truth_gates(v1, valid_v2())
check("9e duplicate_ces 含重复项时报问题", any("CG012" in x for x in p))
v1 = valid_v1()
v1["CG006"]["manual_truth_per_ce"] = ["CE001"]
p = mem.check_truth_gates(v1, valid_v2())
check("9f per_ce 写成列表时记问题、不崩溃", any("CG006" in x for x in p))
v1 = valid_v1()
v1["CG006"]["manual_truth_per_ce"] = {"CE001": ["胜者"]}
p = mem.check_truth_gates(v1, valid_v2())
check("9h per_ce 值为列表（不可哈希）时记问题、不崩溃",
      any("CG006" in x for x in p))
v1 = valid_v1()
v1["CG012"]["manual_truth_duplicate_ces"] = ["CE001", ["CE002"]]
p = mem.check_truth_gates(v1, valid_v2())
check("9i duplicate_ces 元素为列表（不可哈希）时记问题、不崩溃",
      any("CG012" in x for x in p))
v2 = valid_v2()
v2["CG001"]["manual_truth_winner_ce"] = "CE001"
v2["CG001"]["manual_truth_duplicate_ces"] = ["CE001"]
v2["CG001"]["manual_truth_per_ce"] = {"CE001": "胜者"}
p = mem.check_truth_gates(valid_v1(), v2)
check("9g v2 verdict 仍为未标注但残留 winner/dups/per_ce 时报问题",
      any("CG001" in x and "v2" in x for x in p))

# --- 10. main() 集成：退出码接线 + summary 字段 ---
import shutil
import subprocess
import tempfile


def _copy_cards(src_v1, src_v2, dst):
    for src, name in ((src_v1, "v1"), (src_v2, "v2")):
        d = Path(dst) / name
        shutil.copytree(src, d)
    return Path(dst) / "v1", Path(dst) / "v2"


tmp10 = Path(tempfile.mkdtemp(prefix="mem_main_"))
try:
    v1d, v2d = _copy_cards(mem.V1_DIR, mem.V2_DIR, tmp10)
    inv = tmp10 / "remote_inventory.json"
    inv.write_text(json.dumps(
        {"baseline_remote_main": "test",
         "source": "test", "verified_at": "2026-12-12",
         "method": "test", "remote_b64_present": []},
        ensure_ascii=False), encoding="utf-8")
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, %r)\n"
        "import make_evidence_manifest as mem\n"
        "mem.V1_DIR = Path(%r)\n"
        "mem.V2_DIR = Path(%r)\n"
        "sys.argv = ['make_evidence_manifest.py', '--remote-inventory', %r]\n"
        "mem.main()\n"
        % (str(_CODE_DIR), str(v1d), str(v2d), str(inv)))
    driver = tmp10 / "driver_main.py"
    driver.write_text(code, encoding="utf-8")
    r = subprocess.run([sys.executable, str(driver)], capture_output=True,
                       text=True, timeout=180)
    m = json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    check("10a main() 正常数据：退出码 0、problems 为空",
          r.returncode == 0 and m["problems"] == [])
    check("10b main() 正常数据：summary 含分版本未标注字段、不含旧 combined 字段",
          "manual_truth_all_unannotated_v1" in m["summary"]
          and "manual_truth_all_unannotated_v2" in m["summary"]
          and "manual_truth_all_unannotated" not in m["summary"])
    # 损坏一处 v1 真值后重跑：退出码非零、problems 非空
    bad = json.loads((v1d / "CG001_evidence.json").read_text(encoding="utf-8"))
    bad["manual_truth"]["verdict"] = "未标注"
    (v1d / "CG001_evidence.json").write_text(
        json.dumps(bad, ensure_ascii=False, indent=1), encoding="utf-8")
    r = subprocess.run([sys.executable, str(driver)], capture_output=True,
                       text=True, timeout=180)
    m = json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    check("10c main() v1 残留未标注：退出码非零、problems 非空",
          r.returncode != 0 and len(m["problems"]) > 0)
finally:
    shutil.rmtree(tmp10, ignore_errors=True)

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
for n in fails:
    print("FAILED: " + n)
sys.exit(1 if fails else 0)
