# -*- coding: utf-8 -*-
"""证据材料机器清点（GPT 第十四轮补充核验 §6 第 2 条，2026-12-12）。

清点 22 组冲突证据卡（v1 生成版 + v2 口径修复版）与两套整图/验收
核对材料，输出 manifest.json。只读本地文件 + 一份远程清点输入
（--remote-inventory，人工用只读 GitHub API 核对后写入，文件自带
核对方法与时间）；不改生产代码、不推仓。

清点项（每组）：JSON 数、PNG 数、可解码数（PIL verify）、CE 数、
tile 数、人工真值状态、远程 base64 入仓状态、SHA256。
可解码 = PIL 能打开并 verify 通过；远程状态只认 remote-inventory
文件里的实测记录，不猜。

运行：~/workspace/.py312/python/bin/python3.12 \\
    code/make_evidence_manifest.py \\
    --remote-inventory qa/stitch_pilot/conflict_evidence_cards_20261212/remote_inventory_20261212_writeback.json
（系统 python3.12 stdlib 缺 json，别用它；PYTHONPATH=.pylibs 按需。
本次重生成用的就是上面这份输入（远程 main 2ee699c06 实测，visual 目录
远程 present）；docstring 此前误写成 remote_inventory_20261212.json
（基线 bdad3721、visual absent），冷读 Y-3 / Gimi 低-3 已纠正；产物
manifest 的 remote_inventory_file 字段也写明本次输入，复核可复现。）
产物：qa/stitch_pilot/conflict_evidence_cards_20261212/manifest.json
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))

V1_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"
V2_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261212"
VISUAL_DIRS = [
    _PROJECT_ROOT / "qa/work_acceptance_r03c04/visual_check_20261208",
    _PROJECT_ROOT / "qa/stitch_pilot/whole_image_check_20261208",
]

# 真值质量门（GPT 第十六轮 F16-02，2026-12-12）：
# v1 本轮已标注，预期分布由显式配置锁定；未来允许新分布时改此处预期值，
# 不要静默放行。v2 仍为未标注预期状态，不与 v1 混算。
ALLOWED_VERDICTS = {"合法连接", "重复观测", "无法判断", "未标注"}
# 2026-12-15 用户拍板 CG008 无法判断→重复观测（2026-12-16 写回），
# 当前分布 11/11/0；历史 Gimi 基线 11/10/1 见 writeback 模块 WRITEBACK。
EXPECTED_V1_DISTRIBUTION = {"合法连接": 11, "重复观测": 11}
EXPECTED_V2_VERDICT = "未标注"

# 数据集成员集合（GPT 第十七轮 F17-01，2026-12-12）：冻结的 22 个 CG ID。
# 真值门以此清单为准，不只看传入字典里有什么；目录混入旧卡/重复卡/
# 其他批次卡时，额外条目必须报问题、不得静默漏出 manifest。
EXPECTED_GROUP_IDS = {"CG%03d" % i for i in range(1, 23)}

# 证据文件命名（GPT 第十八轮 F18-02，2026-12-12）：三类文件分别清点。
_EVIDENCE_RE = re.compile(r"^(CG\d+)_evidence\.(json|png\.b64\.txt|png)$")
# 目录里非证据卡的已知辅助文件（冻结清单）：白名单外的任何文件都报问题。
# v1 目录：README、Gimi 人工真值标注、gimi_prompt_cards、png_sha256；v2 目录：
# README、manifest.json、remote_inventory_*.json。真实数据回归须 0 问题，
# 新出现的未知文件不得静默放过。
KNOWN_NON_EVIDENCE_FILES = frozenset({
    "README.md", "manifest.json",
    "Gimi人工真值标注_20261212.md", "gimi_prompt_cards.txt", "png_sha256.txt",
})


def _is_known_non_evidence(name):
    if name in KNOWN_NON_EVIDENCE_FILES:
        return True
    return name.startswith("remote_inventory_") and name.endswith(".json")


def _bad_value_desc(v):
    """异常字段值描述：None 记 null，空字符串记空字符串，其余记类型名。"""
    if v is None:
        return "null"
    if isinstance(v, str) and v == "":
        return "空字符串"
    return type(v).__name__


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decodable_png(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def _card_entry(cards_dir, gid):
    js = cards_dir / ("%s_evidence.json" % gid)
    png = cards_dir / ("%s_evidence.png" % gid)
    b64 = cards_dir / ("%s_evidence.png.b64.txt" % gid)
    entry = {"json_present": js.is_file(),
             "png_present": png.is_file(),
             "png_decodable": decodable_png(png) if png.is_file() else False,
             "png_sha256": sha256(png) if png.is_file() else None,
             "png_bytes": png.stat().st_size if png.is_file() else None,
             "b64_present_local": b64.is_file(),
             "b64_bytes": b64.stat().st_size if b64.is_file() else None,
             "json_parse_error": False}
    if js.is_file():
        try:
            data = json.loads(js.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            # 损坏的 JSON 不得撞崩整轮清点（冷读 Y-2 / 复审 Y-1）：解析失败
            # 与结构错误（顶层非 dict、CE 缺 continuation_id、continuation_edges
            # 非列表、CE 元素 null、manual_truth 非 dict）一并记错、字段置空，
            # 由门禁与 main() 报“JSON 无法解析”。只包 json.loads 不够——字段
            # 抽取也在 try 之外同样会崩，复审实测确认。
            entry["json_parse_error"] = True
            entry["ce_count"] = None
            entry["ce_ids"] = []
            entry["ce_id_problems"] = []
            entry["tile_count"] = None
            entry["manual_truth_verdict"] = None
            entry["manual_truth_winner_ce"] = None
            entry["manual_truth_duplicate_ces"] = None
            entry["manual_truth_per_ce"] = None
            entry["card_version"] = "v1"
            return entry
        try:
            edges = data.get("continuation_edges", [])
            entry["ce_count"] = len(edges)
            # F18-01：逐项验证 continuation_id 为非空字符串。list/dict
            # 之类的不可哈希值此前直接进了 ce_ids，后续 set(ce_ids) 抛
            # TypeError 使真值门崩溃；int/null 则静默通过。异常项记组内
            # CE 序号及字段问题，只把规范化后的字符串传入后续集合运算。
            ce_ids = []
            ce_id_problems = []
            seen_ce_ids = set()
            for idx, c in enumerate(edges):
                cid = c["continuation_id"]
                if isinstance(cid, str) and cid:
                    if cid in seen_ce_ids:
                        # 冷读 Y-1：同卡 CE ID 重复此前静默放过——set()
                        # 比较把重复折叠掉了。重复项记问题、不再追加。
                        ce_id_problems.append(
                            "CE 序号 %d continuation_id %s 与前面 CE 重复"
                            % (idx, cid))
                    else:
                        seen_ce_ids.add(cid)
                        ce_ids.append(cid)
                else:
                    ce_id_problems.append(
                        "CE 序号 %d continuation_id 应为非空字符串，实为 %s"
                        % (idx, _bad_value_desc(cid)))
            entry["ce_ids"] = ce_ids
            entry["ce_id_problems"] = ce_id_problems
            entry["tile_count"] = len(data.get("tiles", []))
            mt = data.get("manual_truth", {}) or {}
            entry["manual_truth_verdict"] = mt.get("verdict")
            entry["manual_truth_winner_ce"] = mt.get("winner_ce")
            entry["manual_truth_duplicate_ces"] = mt.get("duplicate_ces")
            entry["manual_truth_per_ce"] = mt.get("per_ce")
            entry["card_version"] = data.get("card_version", "v1")
        except (TypeError, KeyError, AttributeError):
            # 结构错误与解析失败同口径：记错、字段置空，不崩溃。
            entry["json_parse_error"] = True
            entry["ce_count"] = None
            entry["ce_ids"] = []
            entry["ce_id_problems"] = []
            entry["tile_count"] = None
            entry["manual_truth_verdict"] = None
            entry["manual_truth_winner_ce"] = None
            entry["manual_truth_duplicate_ces"] = None
            entry["manual_truth_per_ce"] = None
            entry["card_version"] = "v1"
    return entry


def inventory_cards(cards_dir):
    out = {}
    for i in range(1, 23):
        gid = "CG%03d" % i
        out[gid] = _card_entry(cards_dir, gid)
    # 目录里 CG001–CG022 之外的 *_evidence.json 也要收进来（GPT 第十七轮
    # F17-01）：否则混入的旧卡/重复卡/其他批次卡在清点层就被静默忽略，
    # 真值门再严也看不到它。额外条目由 check_truth_gates 报问题。
    for js in sorted(cards_dir.glob("*_evidence.json")):
        # Gimi 低-1：glob 不滤 is_file() 时，同名子目录（如
        # CG099_evidence.json/）会造出 json_present=False 的幽灵条目
        # 进 manifest["groups"]，使 summary["groups"] 变 23。
        if not js.is_file():
            continue
        gid = js.name[:-len("_evidence.json")]
        if gid not in out:
            out[gid] = _card_entry(cards_dir, gid)
    return out


def scan_directory_files(cards_dir, label):
    """按 JSON、PNG、base64 三类分别清点目录（GPT 第十八轮 F18-02）。

    inventory_cards 只扫描 *_evidence.json，孤立 PNG / base64 在清点层
    就不可见。返回 (inventory, problems)：inventory 按组建文件集合并
    分别列出孤立 JSON、孤立 PNG、孤立 base64、异常命名文件。

    孤立定义：JSON 无配对 PNG；PNG 无配对 JSON；base64 无配对 JSON。
    base64 缺失本身不是问题（v2 的 base64 只在远程，不落本地）。
    冻结清单外的组号另行注明。白名单外的任何文件都报异常命名问题。
    """
    inventory = {"files": {}, "orphan_json": [], "orphan_png": [],
                 "orphan_b64": [], "abnormal_names": [],
                 "non_file_entries": []}
    problems = []
    if not cards_dir.is_dir():
        problems.append("%s 目录缺失：%s" % (label, cards_dir))
        return inventory, problems
    seen_lower = {}
    for p in sorted(cards_dir.iterdir()):
        if not p.is_file():
            # 冷读 Y-2：子目录此前被静默跳过——目录里放 CG099_evidence.png
            # 也报不出问题。非文件条目记问题并单列进清点。
            inventory["non_file_entries"].append(p.name)
            problems.append("%s 非文件条目 %s（目录/链接等，未清点，需人工确认）"
                            % (label, p.name))
            continue
        m = _EVIDENCE_RE.match(p.name)
        if m:
            gid, suffix = m.group(1), m.group(2)
            kind = {"json": "json", "png": "png",
                    "png.b64.txt": "b64"}[suffix]
            inventory["files"].setdefault(
                gid, {"json": [], "png": [], "b64": []})[kind].append(p.name)
        elif _is_known_non_evidence(p.name):
            continue
        else:
            inventory["abnormal_names"].append(p.name)
            if p.name.lower() in seen_lower:
                problems.append(
                    "%s 异常命名文件 %s（与 %s 疑似重复命名）"
                    % (label, p.name, seen_lower[p.name.lower()]))
            else:
                problems.append("%s 异常命名文件 %s（不在证据文件命名规范内）"
                                % (label, p.name))
        seen_lower.setdefault(p.name.lower(), p.name)
    for gid in sorted(inventory["files"]):
        kinds = inventory["files"][gid]
        outside = "（不在冻结的 22 组 ID 清单内）" \
            if gid not in EXPECTED_GROUP_IDS else ""
        for kind, orphan_key, desc in (
                ("json", "orphan_json", "孤立 JSON，无配对 PNG"),
                ("png", "orphan_png", "孤立 PNG，无配对 JSON"),
                ("b64", "orphan_b64", "孤立 base64，无配对 JSON")):
            if kinds[kind] and not kinds["json" if kind != "json" else "png"]:
                inventory[orphan_key].append(gid)
                problems.append("%s %s %s（%s）%s"
                                % (label, gid, desc,
                                   "、".join(kinds[kind]), outside))
        for kind in ("json", "png", "b64"):
            if len(kinds[kind]) > 1:
                problems.append("%s %s 重复 %s 文件：%s"
                                % (label, gid, kind, "、".join(kinds[kind])))
    return inventory, problems


def _check_ce_ids(raw_ce_ids, gid, label, problems):
    """CE ID 逐项验证（GPT 第十八轮 F18-01 + 冷读 Y-1/Y-1b + Gimi 中-1）。

    v1/v2 两循环同调：逐项验 continuation_id 为非空字符串、查重复，
    只返回规范化后的字符串。list/dict 等不可哈希值此前进了 ce_ids，
    后续 set(ce_ids) 抛 TypeError 使真值门崩溃；重复 ID 此前被 set()
    比较折叠、静默放过。
    """
    ce_ids = []
    if not isinstance(raw_ce_ids, list):
        problems.append("%s %s ce_ids 应为列表，实为 %s"
                        % (gid, label, type(raw_ce_ids).__name__))
        return ce_ids
    seen = set()
    for idx, cid in enumerate(raw_ce_ids):
        if isinstance(cid, str) and cid:
            if cid in seen:
                problems.append(
                    "%s %s CE 序号 %d continuation_id %s 与前面 CE 重复"
                    % (gid, label, idx, cid))
            else:
                seen.add(cid)
                ce_ids.append(cid)
        else:
            problems.append(
                "%s %s CE 序号 %d continuation_id 应为非空字符串，实为 %s"
                % (gid, label, idx, _bad_value_desc(cid)))
    return ce_ids


def check_truth_gates(v1, v2):
    """真值质量门（GPT 第十六轮 F16-02）：返回问题列表，空表 = 通过。

    v1：22/22 均有 manual_truth、verdict 在允许值内且不得残留“未标注”；
    组级分类总数与 EXPECTED_V1_DISTRIBUTION 一致；winner/duplicate_ces/
    per_ce 基本不变式。v2：22/22 均应为预期状态“未标注”，不与 v1 混算。
    数据集成员集合（GPT 第十七轮 F17-01）：v1/v2 均须恰好是冻结的 22 个
    CG ID，缺失/额外 ID 各自报具体问题，不依赖字典索引触发 KeyError。
    """
    problems = []
    # --- 数据集成员集合门（GPT 第十七轮 F17-01）---
    for label, data in (("v1", v1), ("v2", v2)):
        if len(data) != len(EXPECTED_GROUP_IDS):
            problems.append("%s 组数应为 %d，实为 %d"
                            % (label, len(EXPECTED_GROUP_IDS), len(data)))
        missing = sorted(EXPECTED_GROUP_IDS - set(data))
        extra = sorted(set(data) - EXPECTED_GROUP_IDS)
        for gid in missing:
            problems.append("%s 缺卡 %s（不在冻结的 22 组 ID 清单内）"
                            % (label, gid))
        for gid in extra:
            problems.append("%s 多余卡 %s（不在冻结的 22 组 ID 清单内）"
                            % (label, gid))
    if set(v1) != set(v2):
        problems.append("v1/v2 ID 集合不一致：仅 v1 有 %s，仅 v2 有 %s"
                        % (sorted(set(v1) - set(v2)),
                           sorted(set(v2) - set(v1))))
    for gid in sorted(v1):
        g = v1[gid]
        if g.get("json_parse_error"):
            # 损坏的 JSON 先记问题，不再往下取字段（冷读 Y-2）。
            problems.append("%s v1 JSON 无法解析" % gid)
            continue
        verdict = g.get("manual_truth_verdict")
        if verdict is None:
            problems.append("%s v1 缺 manual_truth" % gid)
            continue
        if not isinstance(verdict, str):
            # 非字符串 verdict 不得撞崩门禁：`verdict not in set` 对 list/
            # dict 会抛 TypeError: unhashable（冷读 Y-1 / Gimi 中-1）。
            problems.append("%s v1 verdict 应为字符串，实为 %s"
                            % (gid, type(verdict).__name__))
            continue
        if verdict not in ALLOWED_VERDICTS:
            problems.append("%s v1 verdict 非法：%r" % (gid, verdict))
            continue
        if verdict == "未标注":
            problems.append("%s v1 仍为未标注（本轮已标注组不得残留未标注）" % gid)
            continue
        ce_ids = _check_ce_ids(g.get("ce_ids"), gid, "v1", problems)
        # Gimi 低-1：ce_id_problems 为字符串时逐字符展开成垃圾问题。
        # 只接受列表，其他类型记一条问题。
        _probs = g.get("ce_id_problems") or []
        if isinstance(_probs, list):
            for p in _probs:
                problems.append("%s v1 %s" % (gid, p))
        else:
            problems.append("%s v1 ce_id_problems 应为列表，实为 %s"
                            % (gid, type(_probs).__name__))
        per_ce = g.get("manual_truth_per_ce")
        winner = g.get("manual_truth_winner_ce")
        winner_ok = winner is None or isinstance(winner, str)
        if not winner_ok:
            problems.append("%s v1 winner_ce 应为字符串或 null，实为 %s"
                            % (gid, _bad_value_desc(winner)))
        dups = g.get("manual_truth_duplicate_ces")
        if not isinstance(per_ce, dict):
            problems.append("%s v1 per_ce 应为对象" % gid)
            continue
        if not all(isinstance(k, str) and isinstance(v, str)
                   for k, v in per_ce.items()):
            problems.append("%s v1 per_ce 键/值应为字符串" % gid)
            continue
        if set(per_ce.values()) - {"胜者", "非胜者", "无法判断", "重复观测"}:
            problems.append("%s v1 per_ce 含值域外取值" % gid)
        if not isinstance(dups, list):
            problems.append("%s v1 duplicate_ces 应为列表" % gid)
            dups = []
        if not all(isinstance(d, str) for d in dups):
            problems.append("%s v1 duplicate_ces 元素应为字符串" % gid)
            dups = [d for d in dups if isinstance(d, str)]
        if any(d not in ce_ids for d in dups):
            problems.append("%s v1 duplicate_ces 含组外 CE" % gid)
        if len(dups) != len(set(dups)):
            problems.append("%s v1 duplicate_ces 含重复项" % gid)
        if set(per_ce) != set(ce_ids):
            problems.append("%s v1 per_ce 键集合与 CE 清单不一致" % gid)
        if verdict == "合法连接":
            if not winner_ok:
                # 类型问题已记，跳过依赖 winner 的字典查询（per_ce.get
                # 不可哈希 winner 会崩）；其余不变式继续查。
                pass
            elif winner is None or per_ce.get(winner) != "胜者":
                problems.append("%s v1 合法连接组 winner 不是唯一胜者" % gid)
            if winner_ok and any(v != "非胜者" for k, v in per_ce.items()
                                 if k != winner):
                problems.append("%s v1 合法连接组非 winner 的 per_ce 不全是非胜者"
                                % gid)
            if dups:
                problems.append("%s v1 合法连接组 duplicate_ces 应为空" % gid)
        if verdict == "重复观测":
            if winner is not None or not dups:
                problems.append(
                    "%s v1 重复观测组 winner 应为 null 且 duplicate_ces 非空" % gid)
            if "胜者" in per_ce.values():
                problems.append("%s v1 重复观测组 per_ce 不得含胜者" % gid)
        if verdict == "无法判断":
            if winner is not None or dups:
                problems.append("%s v1 无法判断组不得有胜者/重复" % gid)
            if any(v != "无法判断" for v in per_ce.values()):
                problems.append("%s v1 无法判断组 per_ce 应全为“无法判断”" % gid)
    counts = {}
    for g in v1.values():
        v = g.get("manual_truth_verdict")
        # 非字符串 verdict 已在逐组循环里记过问题；计数时先验类型，
        # 否则 `v in dict` 对 list/dict 会抛 TypeError: unhashable。
        if isinstance(v, str) and v in EXPECTED_V1_DISTRIBUTION:
            counts[v] = counts.get(v, 0) + 1
    if counts != EXPECTED_V1_DISTRIBUTION:
        problems.append("v1 组级分类总数 %s 与预期 %s 不一致"
                        % (counts, EXPECTED_V1_DISTRIBUTION))
    for gid in sorted(v2):
        g2 = v2[gid]
        if g2.get("json_parse_error"):
            problems.append("%s v2 JSON 无法解析" % gid)
            continue
        # Gimi 中-1 / 冷读 Y-1b：v2 循环此前完全不读 ce_id_problems、
        # 不校验 ce_ids——v2 卡出现不可哈希/重复 continuation_id 时
        # _card_entry 虽记了问题，门仍返回 []、main() 以退出码 0 静默
        # 放行。与 v1 同调：先验 CE ID 再往下查。
        _check_ce_ids(g2.get("ce_ids"), gid, "v2", problems)
        _probs2 = g2.get("ce_id_problems") or []
        if isinstance(_probs2, list):
            for p in _probs2:
                problems.append("%s v2 %s" % (gid, p))
        else:
            problems.append("%s v2 ce_id_problems 应为列表，实为 %s"
                            % (gid, type(_probs2).__name__))
        verdict = g2.get("manual_truth_verdict")
        if not isinstance(verdict, str):
            problems.append("%s v2 verdict 应为字符串，实为 %s"
                            % (gid, type(verdict).__name__))
            continue
        if verdict != EXPECTED_V2_VERDICT:
            problems.append("%s v2 verdict 应为预期状态“未标注”，实为 %r"
                            % (gid, verdict))
        if (g2.get("manual_truth_winner_ce") is not None
                or g2.get("manual_truth_duplicate_ces")
                or g2.get("manual_truth_per_ce")):
            problems.append("%s v2 未标注状态不应含 winner/duplicate_ces/per_ce"
                            % gid)
    return problems


def _relpath(p):
    """项目内路径取相对路径，项目外（如测试临时目录）取绝对路径，不抛错。"""
    try:
        return p.relative_to(_PROJECT_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def _verdict_counts(data):
    """按 verdict 计数，键一律取字符串，永不崩溃（冷读 Y-1 / Gimi 中-1）。

    正常 verdict 本身就是字符串，键不变；None 记 "<缺失>"，非字符串记
    "<非字符串:类型名>"。旧写法 `sorted({verdict...})` 在 verdict 为
    list/dict 时建 set 即崩、为 int 时排序即崩。
    """
    counts = {}
    for g in data.values():
        v = g.get("manual_truth_verdict")
        if isinstance(v, str):
            k = v
        elif v is None:
            k = "<缺失>"
        else:
            k = "<非字符串:%s>" % type(v).__name__
        counts[k] = counts.get(k, 0) + 1
    return counts


def _discovery_note(data):
    """F18-03：控制台区分“冻结基准 22 组”与“目录实际发现数量”，
    分母取冻结清单长度，不固定写死。

    冷读 Y-3/Y-3b：发现数按实际存在 JSON 文件的条目计数（json_present），
    并按 ID 集合比对写明缺谁、多谁——净数会掩盖“缺一多一”组合。
    Gimi 低-2：文案写明计数口径是 JSON 文件。"""
    frozen = len(EXPECTED_GROUP_IDS)
    present = sorted(gid for gid, e in data.items()
                     if isinstance(e, dict) and e.get("json_present"))
    missing = sorted(EXPECTED_GROUP_IDS - set(present))
    extra = sorted(set(present) - EXPECTED_GROUP_IDS)
    base = "（冻结基准 %d 组；目录实际发现 %d 个条目" % (frozen, len(present))
    if not missing and not extra:
        return base + "，与基准一致；按 JSON 文件计）"
    parts = []
    if missing:
        parts.append("缺 %d 个，缺：%s" % (len(missing), "、".join(missing)))
    if extra:
        parts.append("含 %d 个额外项，多：%s" % (len(extra), "、".join(extra)))
    return base + "；" + "；".join(parts) + "；按 JSON 文件计）"


def inventory_visual():
    out = {}
    for d in VISUAL_DIRS:
        files = []
        for p in sorted(d.iterdir()):
            if not p.is_file():
                continue
            files.append({"name": p.name, "bytes": p.stat().st_size,
                          "sha256": sha256(p)})
        out[_relpath(d)] = {
            "files": files, "total_bytes": sum(f["bytes"] for f in files)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote-inventory", required=True,
                    help="远程清点输入 JSON（只读 API 核对后写入）")
    args = ap.parse_args()
    remote = json.loads(Path(args.remote_inventory).read_text(encoding="utf-8"))
    v1 = inventory_cards(V1_DIR)
    v2 = inventory_cards(V2_DIR)
    problems = []
    # F18-02：JSON、PNG、base64 三类分别清点目录；孤立文件与异常命名
    # 在此报问题、进 manifest，退出码随 problems 非空而非零。
    dir_v1, dir_problems_v1 = scan_directory_files(V1_DIR, "v1")
    dir_v2, dir_problems_v2 = scan_directory_files(V2_DIR, "v2")
    problems.extend(dir_problems_v1)
    problems.extend(dir_problems_v2)
    # 校验循环走 v1/v2 并集、双向 .get（Gimi 中-2）：只走 v1 时，仅 v2 有的
    # 卡的 PNG 不会被检查，groups 里也没有它，summary 与 v2 计数自相矛盾。
    for gid in sorted(set(v1) | set(v2)):
        v1g = v1.get(gid)
        v2g = v2.get(gid)
        if v1g is None:
            problems.append("%s v1 缺卡（manifest 未含该组 v1）" % gid)
            # 单侧分支只查 JSON 缺失就 continue 是漏检（复审 Y-3/L-2）：
            # 仅 v2 有的卡的 PNG 也要查可解码。
            if v2g is not None:
                if not v2g["json_present"]:
                    problems.append("%s JSON 缺失" % gid)
                if not v2g["png_decodable"]:
                    problems.append("%s PNG 不可解码" % gid)
            continue
        if v2g is None:
            # 缺卡走显式问题，不依赖字典索引触发 KeyError（GPT 第十七轮 F17-01）。
            problems.append("%s v2 缺卡（manifest 未含该组 v2）" % gid)
            if not v1g["json_present"]:
                problems.append("%s JSON 缺失" % gid)
            if not v1g["png_decodable"]:
                problems.append("%s PNG 不可解码" % gid)
            continue
        if not v1g["json_present"] or not v2g["json_present"]:
            problems.append("%s JSON 缺失" % gid)
        if not v1g["png_decodable"] or not v2g["png_decodable"]:
            problems.append("%s PNG 不可解码" % gid)
        # JSON 缺失时条目没有 ce_count 键：不直接索引，用 .get，缺失已由
        # 上面的“JSON 缺失”问题报出（GPT 第十七轮 F17-01 的 KeyError 路径）。
        if (v1g.get("ce_count") is not None
                and v2g.get("ce_count") is not None
                and v1g["ce_count"] != v2g["ce_count"]):
            problems.append("%s v1/v2 CE 数不一致" % gid)
        # 真值已标注不是问题（2026-12-12 写回后 v1 22 组均已标注；只记录 verdict，
        # 不再当问题报；旧口径“不是未标注即问题”随写回作废，见台账 §三十八）。
    remote_b64 = set(remote.get("remote_b64_present", []))
    # remote_b64_present 补丁走 v1/v2 并集（复审 Y-3）：只走 v1 时，单侧卡
    # 进 groups 后缺该键。
    for gid in sorted(set(v1) | set(v2)):
        for g in (v1.get(gid), v2.get(gid)):
            if g is not None:
                g["remote_b64_present"] = (
                    "%s_evidence.png.b64.txt" % gid) in remote_b64
    problems.extend(check_truth_gates(v1, v2))
    # groups 字典走 v1/v2 并集、双向 .get、缺失方 None 占位（Gimi 中-2）：
    # 只按 v1 生成时，仅 v2 有的卡进不了 groups，summary groups 与 v2 计
    # 数自相矛盾。summary 的 groups 由实际入 manifest 的组数计算，不固定
    # 写 22；成员集合是否与冻结清单一致另记显式字段（GPT 第十七轮 F17-01）。
    groups = {gid: {"v1": v1.get(gid), "v2": v2.get(gid)}
              for gid in sorted(set(v1) | set(v2))}
    membership_valid = (set(v1) == set(v2) == EXPECTED_GROUP_IDS)
    manifest = {
        "generated_by": "code/make_evidence_manifest.py",
        "generated_at": "2026-12-12",
        "baseline_remote_main": remote.get("baseline_remote_main"),
        "remote_inventory": {
            "source": remote.get("source"),
            "verified_at": remote.get("verified_at"),
            "method": remote.get("method"),
        },
        # 本次重生成实际用的远程清点输入文件（冷读 Y-3 / Gimi 低-3：docstring
        # 命令与产物输入不一致，必须在产物里写明，复核才可复现）。
        "remote_inventory_file": _relpath(Path(args.remote_inventory)),
        "cards_v1_dir": _relpath(V1_DIR),
        "cards_v2_dir": _relpath(V2_DIR),
        "summary": {
            "groups": len(groups),
            "groups_membership_valid": membership_valid,
            "v1_json": sum(1 for g in v1.values() if g["json_present"]),
            "v1_png": sum(1 for g in v1.values() if g["png_present"]),
            "v1_png_decodable": sum(
                1 for g in v1.values() if g["png_decodable"]),
            "v1_remote_b64": sum(
                1 for g in v1.values() if g["remote_b64_present"]),
            "v1_remote_b64_missing": sorted(
                gid for gid, g in v1.items()
                if not g["remote_b64_present"]),
            "v2_json": sum(1 for g in v2.values() if g["json_present"]),
            "v2_png": sum(1 for g in v2.values() if g["png_present"]),
            "v2_png_decodable": sum(
                1 for g in v2.values() if g["png_decodable"]),
            "v2_ce_total": sum(g.get("ce_count") or 0 for g in v2.values()),
            # 旧 combined 字段 manual_truth_all_unannotated 已废弃（GPT 第十六轮
            # F16-02：v1 已标注、v2 未标注的混合场景下易误读为质量结论）；
            # 改为按版本分开的显式字段。
            "manual_truth_all_unannotated_v1": all(
                g.get("manual_truth_verdict") == "未标注"
                for g in v1.values()),
            "manual_truth_all_unannotated_v2": all(
                g.get("manual_truth_verdict") == "未标注"
                for g in v2.values()),
            # 写回后（2026-12-12）v1 22 组均已标注：按 verdict 计数，供复核。
            "manual_truth_annotated_v1": _verdict_counts(v1),
            "manual_truth_annotated_v2": _verdict_counts(v2),
        },
        "groups": groups,
        "directory_inventory": {"v1": dir_v1, "v2": dir_v2},
        "visual_materials": inventory_visual(),
        "visual_materials_remote": remote.get("visual_materials_remote"),
        "regeneration": {
            "cards": "PYTHONPATH=.pylibs <py312>/python3.12 "
                     "code/make_conflict_evidence_cards.py（v2，写新目录；"
                     "重跑逐字节一致，2026-12-12 实测）",
            "visual_check": "qa/work_acceptance_r03c04/visual_check_20261208/"
                            "make_visual_check.py + make_table.py",
            "whole_image": "qa/stitch_pilot/whole_image_check_20261208/"
                           "build_data.py + draw_whole_image.py",
        },
        "problems": problems,
    }
    out_path = V2_DIR / "manifest.json"
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    frozen = len(EXPECTED_GROUP_IDS)
    print("清点：v1 JSON %d/%d，PNG %d/%d，可解码 %d/%d，远程 base64 %d/%d%s"
          % (manifest["summary"]["v1_json"], frozen,
             manifest["summary"]["v1_png"], frozen,
             manifest["summary"]["v1_png_decodable"], frozen,
             manifest["summary"]["v1_remote_b64"], frozen,
             _discovery_note(v1)))
    print("清点：v2 JSON %d/%d，PNG %d/%d，可解码 %d/%d，CE 共 %d 条%s"
          % (manifest["summary"]["v2_json"], frozen,
             manifest["summary"]["v2_png"], frozen,
             manifest["summary"]["v2_png_decodable"], frozen,
             manifest["summary"]["v2_ce_total"],
             _discovery_note(v2)))
    print("清点：远程缺 base64：%s"
          % "、".join(manifest["summary"]["v1_remote_b64_missing"]))
    print("清点：问题 %d 项" % len(problems))
    for p in problems:
        print("  PROBLEM: " + p)
    print("完成：%s" % out_path)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
