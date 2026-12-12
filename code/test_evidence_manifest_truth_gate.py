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

# --- 11. 数据集成员集合门（GPT 第十七轮 F17-01）---
v2 = valid_v2()
v2["CG023"] = entry("未标注", ["CE001"])
p = mem.check_truth_gates(valid_v1(), v2)
check("11a v2 增加一张合法未标注卡（CG023）时报问题",
      any("CG023" in x and "多余" in x for x in p))
v2 = valid_v2()
del v2["CG010"]
try:
    p = mem.check_truth_gates(valid_v1(), v2)
    check("11b v2 缺少一张卡（CG010）时返回明确问题、不抛异常",
          any("CG010" in x and "缺卡" in x for x in p))
except Exception as e:
    check("11b v2 缺少一张卡（CG010）时返回明确问题、不抛异常", False)
    print("  EXCEPTION: %r" % e)
v2 = valid_v2()
del v2["CG010"]
v2["CG999"] = entry("未标注", ["CE001"])
p = mem.check_truth_gates(valid_v1(), v2)
check("11c v2 用错误 CG ID 替换一个 ID（CG010→CG999）时报问题",
      any("CG010" in x and "缺卡" in x for x in p)
      and any("CG999" in x and "多余" in x for x in p))
v1 = valid_v1()
v1["CG023"] = entry("合法连接", ["CE001", "CE002"], "CE001", [],
                    {"CE001": "胜者", "CE002": "非胜者"})
p = mem.check_truth_gates(v1, valid_v2())
check("11d v1 增加一张卡（CG023）时报问题",
      any("CG023" in x and "多余" in x for x in p))
check("11e 正常 22 组 v1/v2：成员集合门 0 问题",
      mem.check_truth_gates(valid_v1(), valid_v2()) == [])

# --- 12. main() 集成：磁盘多卡/缺卡不再静默忽略或 KeyError ---
tmp12 = Path(tempfile.mkdtemp(prefix="mem_main12_"))
try:
    v1d, v2d = _copy_cards(mem.V1_DIR, mem.V2_DIR, tmp12)
    inv = tmp12 / "remote_inventory.json"
    inv.write_text(json.dumps(
        {"baseline_remote_main": "test",
         "source": "test", "verified_at": "2026-12-12",
         "method": "test", "remote_b64_present": []},
        ensure_ascii=False), encoding="utf-8")
    code12 = (
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, %r)\n"
        "import make_evidence_manifest as mem\n"
        "mem.V1_DIR = Path(%r)\n"
        "mem.V2_DIR = Path(%r)\n"
        "sys.argv = ['make_evidence_manifest.py', '--remote-inventory', %r]\n"
        "mem.main()\n"
        % (str(_CODE_DIR), str(v1d), str(v2d), str(inv)))
    driver12 = tmp12 / "driver_main12.py"
    driver12.write_text(code12, encoding="utf-8")
    # 12a：v2 目录多一张合法未标注卡 CG023
    extra = {"continuation_edges": [],
             "tiles": [],
             "manual_truth": {"verdict": "未标注", "winner_ce": None,
                              "duplicate_ces": [], "per_ce": {}},
             "card_version": "v2"}
    (v2d / "CG023_evidence.json").write_text(
        json.dumps(extra, ensure_ascii=False, indent=1), encoding="utf-8")
    r = subprocess.run([sys.executable, str(driver12)], capture_output=True,
                       text=True, timeout=180)
    m = json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    check("12a main() v2 目录多一张合法未标注卡：退出码非零、problems 点名 CG023",
          r.returncode != 0
          and any("CG023" in x for x in m["problems"])
          and "KeyError" not in r.stderr)
    check("12b main() 成员集合无效时 summary 明确标记 groups_membership_valid=false",
          m["summary"].get("groups_membership_valid") is False)
    (v2d / "CG023_evidence.json").unlink()
    # 12c：v2 目录缺一张卡 CG010 的 JSON
    (v2d / "CG010_evidence.json").unlink()
    r = subprocess.run([sys.executable, str(driver12)], capture_output=True,
                       text=True, timeout=180)
    m = json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    check("12c main() v2 缺一张卡：退出码非零、problems 点名 CG010、无 KeyError",
          r.returncode != 0
          and any("CG010" in x for x in m["problems"])
          and "KeyError" not in r.stderr
          and "Traceback" not in r.stderr)
    check("12d main() 缺卡时 summary groups 按实际入 manifest 组数计（22）；"
          "ID 集合本身完整，groups_membership_valid 仍为 true（缺的是文件，"
          "由 JSON 缺失问题报出）",
          m["summary"]["groups"] == 22
          and m["summary"].get("groups_membership_valid") is True
          and any("JSON 缺失" in x and "CG010" in x for x in m["problems"]))
finally:
    shutil.rmtree(tmp12, ignore_errors=True)

# --- 13. 双查复核修补（冷读 Y-1/Y-2、Gimi 中-1/中-2/低-3）---
v1 = valid_v1()
v1["CG001"]["manual_truth_verdict"] = ["合法连接"]
try:
    p = mem.check_truth_gates(v1, valid_v2())
    check("13a v1 verdict 为列表时记问题、不崩溃",
          any("CG001" in x and "字符串" in x for x in p))
except Exception as e:
    check("13a v1 verdict 为列表时记问题、不崩溃", False)
    print("  EXCEPTION: %r" % e)
v1 = valid_v1()
v1["CG001"]["manual_truth_verdict"] = 5
try:
    p = mem.check_truth_gates(v1, valid_v2())
    check("13b v1 verdict 为整数时记问题、不崩溃",
          any("CG001" in x and "字符串" in x for x in p))
except Exception as e:
    check("13b v1 verdict 为整数时记问题、不崩溃", False)
    print("  EXCEPTION: %r" % e)
v2 = valid_v2()
v2["CG001"]["manual_truth_verdict"] = ["未标注"]
try:
    p = mem.check_truth_gates(valid_v1(), v2)
    check("13c v2 verdict 为列表时记问题、不崩溃",
          any("CG001" in x and "字符串" in x for x in p))
except Exception as e:
    check("13c v2 verdict 为列表时记问题、不崩溃", False)
    print("  EXCEPTION: %r" % e)

tmp13 = Path(tempfile.mkdtemp(prefix="mem_main13_"))
try:
    v1d, v2d = _copy_cards(mem.V1_DIR, mem.V2_DIR, tmp13)
    inv = tmp13 / "remote_inventory.json"
    inv.write_text(json.dumps(
        {"baseline_remote_main": "test",
         "source": "test", "verified_at": "2026-12-12",
         "method": "test", "remote_b64_present": []},
        ensure_ascii=False), encoding="utf-8")
    code13 = (
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, %r)\n"
        "import make_evidence_manifest as mem\n"
        "mem.V1_DIR = Path(%r)\n"
        "mem.V2_DIR = Path(%r)\n"
        "sys.argv = ['make_evidence_manifest.py', '--remote-inventory', %r]\n"
        "mem.main()\n"
        % (str(_CODE_DIR), str(v1d), str(v2d), str(inv)))
    driver13 = tmp13 / "driver_main13.py"
    driver13.write_text(code13, encoding="utf-8")

    def _run13():
        return subprocess.run([sys.executable, str(driver13)],
                              capture_output=True, text=True, timeout=180)

    def _manifest13():
        return json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    # 13d：v2 verdict 为整数 123——门能记问题，main() 写 manifest 不崩
    bad = json.loads((v2d / "CG001_evidence.json").read_text(encoding="utf-8"))
    bad["manual_truth"]["verdict"] = 123
    (v2d / "CG001_evidence.json").write_text(
        json.dumps(bad, ensure_ascii=False, indent=1), encoding="utf-8")
    r = _run13()
    m = _manifest13()
    check("13d main() v2 verdict 为整数：退出码非零、manifest 仍写出、无 Traceback",
          r.returncode != 0 and "Traceback" not in r.stderr
          and any("CG001" in x for x in m["problems"]))
    check("13e main() 非字符串 verdict 计数进 manifest、不崩（<非字符串:int>）",
          m["summary"]["manual_truth_annotated_v2"].get("<非字符串:int>") == 1)
    shutil.copytree(mem.V2_DIR, v2d, dirs_exist_ok=True)
    # 13f：v2 目录 CG010 JSON 损坏——清点不崩，报“JSON 无法解析”
    (v2d / "CG010_evidence.json").write_text("{not json", encoding="utf-8")
    r = _run13()
    m = _manifest13()
    check("13f main() v2 JSON 损坏：退出码非零、problems 点名 CG010 无法解析、无 Traceback",
          r.returncode != 0 and "Traceback" not in r.stderr
          and any("CG010" in x and "无法解析" in x for x in m["problems"]))
    shutil.copytree(mem.V2_DIR, v2d, dirs_exist_ok=True)
    # 13g：v2 多一张合法未标注卡——groups 含 CG023、summary groups 与 v2 计数一致
    extra = {"continuation_edges": [],
             "tiles": [],
             "manual_truth": {"verdict": "未标注", "winner_ce": None,
                              "duplicate_ces": [], "per_ce": {}},
             "card_version": "v2"}
    (v2d / "CG023_evidence.json").write_text(
        json.dumps(extra, ensure_ascii=False, indent=1), encoding="utf-8")
    r = _run13()
    m = _manifest13()
    check("13g main() v2 多一张卡：groups 含 CG023（v1 为 None 占位），"
          "summary groups=23 与 v2_json=23 一致",
          "CG023" in m["groups"] and m["groups"]["CG023"]["v1"] is None
          and m["summary"]["groups"] == 23
          and m["summary"]["v2_json"] == 23
          and r.returncode != 0)
    check("13h main() manifest 写明本次远程清点输入文件（remote_inventory_file）",
          m.get("remote_inventory_file", "").endswith("remote_inventory.json"))
finally:
    shutil.rmtree(tmp13, ignore_errors=True)

# --- 14. 复审修补（冷读复审 Y-1/Y-2/Y-3、Gimi 复审 Y-2R/L-2/L-3）---
import copy as _copy


def _bad_card_entry(payload, name="CG001"):
    d = Path(tempfile.mkdtemp(prefix="mem_badcard_"))
    try:
        (d / ("%s_evidence.json" % name)).write_text(
            payload if isinstance(payload, str) else json.dumps(
                payload, ensure_ascii=False), encoding="utf-8")
        return mem._card_entry(d, name)
    finally:
        shutil.rmtree(d, ignore_errors=True)


for _label, _payload in (
        ("14a 顶层为列表的 JSON", "[1, 2]"),
        ("14b CE 缺 continuation_id", {"continuation_edges": [{"x": 1}]}),
        ("14c continuation_edges 非列表", {"continuation_edges": 5}),
        ("14d manual_truth 非 dict", {"continuation_edges": [],
                                      "manual_truth": ["合法连接"]})):
    try:
        _e = _bad_card_entry(_payload)
        check("%s：记 json_parse_error、不崩溃" % _label,
              _e.get("json_parse_error") is True)
    except Exception as e:
        check("%s：记 json_parse_error、不崩溃" % _label, False)
        print("  EXCEPTION: %r" % e)
_e = _bad_card_entry({"continuation_edges": [{"continuation_id": "CE001"}],
                      "manual_truth": {"verdict": "未标注"}})
check("14e 结构正常卡：json_parse_error 为 False",
      _e.get("json_parse_error") is False)

tmp14 = Path(tempfile.mkdtemp(prefix="mem_main14_"))
try:
    v1d, v2d = _copy_cards(mem.V1_DIR, mem.V2_DIR, tmp14)
    inv = tmp14 / "remote_inventory.json"
    inv.write_text(json.dumps(
        {"baseline_remote_main": "test",
         "source": "test", "verified_at": "2026-12-12",
         "method": "test", "remote_b64_present": []},
        ensure_ascii=False), encoding="utf-8")
    code14 = (
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, %r)\n"
        "import make_evidence_manifest as mem\n"
        "mem.V1_DIR = Path(%r)\n"
        "mem.V2_DIR = Path(%r)\n"
        "sys.argv = ['make_evidence_manifest.py', '--remote-inventory', %r]\n"
        "mem.main()\n"
        % (str(_CODE_DIR), str(v1d), str(v2d), str(inv)))
    driver14 = tmp14 / "driver_main14.py"
    driver14.write_text(code14, encoding="utf-8")

    def _run14():
        return subprocess.run([sys.executable, str(driver14)],
                              capture_output=True, text=True, timeout=180)

    def _manifest14():
        return json.loads((v2d / "manifest.json").read_text(encoding="utf-8"))
    # 14f：损坏 JSON 时 ce_count 置 None，不多报假的“CE 数不一致”
    (v2d / "CG010_evidence.json").write_text("{not json", encoding="utf-8")
    r = _run14()
    m = _manifest14()
    check("14f main() v2 JSON 损坏：只报无法解析、不多报 CE 数不一致、无 Traceback",
          r.returncode != 0 and "Traceback" not in r.stderr
          and any("CG010" in x and "无法解析" in x for x in m["problems"])
          and not any("CG010" in x and "CE 数不一致" in x
                      for x in m["problems"]))
    shutil.copytree(mem.V2_DIR, v2d, dirs_exist_ok=True)
    # 14g：单侧 v2-only 卡 + 损坏 PNG——补 PNG 检查
    extra = {"continuation_edges": [],
             "tiles": [],
             "manual_truth": {"verdict": "未标注", "winner_ce": None,
                              "duplicate_ces": [], "per_ce": {}},
             "card_version": "v2"}
    (v2d / "CG023_evidence.json").write_text(
        json.dumps(extra, ensure_ascii=False, indent=1), encoding="utf-8")
    (v2d / "CG023_evidence.png").write_bytes(b"not a png")
    r = _run14()
    m = _manifest14()
    check("14g main() 单侧 v2-only 卡损坏 PNG：报 PNG 不可解码、无 Traceback",
          r.returncode != 0 and "Traceback" not in r.stderr
          and any("CG023" in x and "PNG 不可解码" in x for x in m["problems"]))
    check("14h main() 单侧卡进 groups 后有 remote_b64_present 键",
          "remote_b64_present" in m["groups"]["CG023"]["v2"])
    # 14i：13h 加强——输入文件字段须等于本次实际传入的路径（旧断言只验
    # endswith("remote_inventory.json")，旧输入同样通过，验不出写回输入）
    check("14i manifest remote_inventory_file 等于本次实际传入的输入路径",
          m.get("remote_inventory_file") == str(inv))
finally:
    shutil.rmtree(tmp14, ignore_errors=True)

fails = [n for n, ok in PASS if not ok]
print("\n%d/%d PASS" % (len(PASS) - len(fails), len(PASS)))
for n in fails:
    print("FAILED: " + n)
sys.exit(1 if fails else 0)
