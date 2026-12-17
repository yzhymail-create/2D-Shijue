# -*- coding: utf-8 -*-
"""把 Gimi 22 组人工真值标注写回 v1 证据卡 JSON 的 manual_truth 字段。

依据：qa/stitch_pilot/conflict_evidence_cards_20261210/Gimi人工真值标注_20261212.md
（含 §6 CG010/CG021 hydrogen 复核结论，2026-12-12）。
历史 Gimi 裁定（WRITEBACK 基线映射，2026-12-12）：合法连接 11 组、
重复观测 10 组、多分支节点 0 组、无法判断 1 组（CG008）。
当前状态（用户后续裁定覆盖层 USER_RULING_OVERLAY，2026-12-15 拍板、
2026-12-16 写回）：CG008 改判重复观测（一条线 N15→IP81，长度 100，
CE064/CE065 同一分支重复观测），当前分布合法连接 11 / 重复观测 11 /
无法判断 0。历史映射不改写，覆盖层单独登记，旧值保留 *_revoked
审计字段；当前状态核对以 effective_truth() 为准（GPT 第五轮更正
2026-12-16：区分历史基线与用户裁定覆盖层，不得回退用户裁定）。

写回规则：
- 只改每个 JSON 的 manual_truth 字段，其余字段逐字节不动（dump 用 indent=1、
  ensure_ascii=False，与生成器一致；写前校验原 verdict 必须是“未标注”，
  幂等：已写回且内容一致时跳过，不一致时报错退出）。
- 合法连接组：winner_ce 为唯一胜者 CE；重复观测组：winner_ce=null，
  duplicate_ces 列组内互为重复观测的 CE（不二选一，留待重叠区弧段合并/
  去重规则定唯一代表边）；无法判断组：winner_ce=null，note 写明缺的证据。
- per_ce：逐 CE 裁决（胜者 / 非胜者 / 无法判断），与标注报告逐组表一致；
  唯二例外按组结论归一化并各组 note 写明：CG008 两格（报告表裁决栏写“非胜者”、
  括号注“判不了”，以 §4 判不了清单为准归一化为“无法判断”）、CG011 CE095（见下）。
- duplicate_ces 口径：列组内互为重复观测的 CE（观测同一物理对象/接续）；
  per_ce 记该 CE 作为接续候选的裁决——能明确排除的记“非胜者”（CG011 的 CE095：
  同侧重叠观测、未从焦点向右侧延续；CG012/CG013 的 CE104：同侧底边重影折返连接），
  其余互为重复观测、无法二选一的记“无法判断”。CE095 留在 duplicate_ces 里（同一框的
  重复观测）与记“非胜者”（不能当向右接续的候选）不冲突；CE104 连同一接续的观测都不是，
  故 duplicate_ces 与 per_ce 胜者候选两边都不进。
- CG021：confidence=高（hydrogen 2026-12-13 最终确认，见 code/confirm_cg021_hydrogen_20261213.py）；
  原 §6 复核为 flash-lite（hydrogen 当时 429 额度用完，置信度只记中）。
- CG010：按 §6 hydrogen 复核改判重复观测，原 flash-lite“同一多分支节点 +
  CE095 胜者”作废，CE093/CE095/CE097 全部非胜者。

运行：~/workspace/.py312/python/bin/python3.12 code/writeback_manual_truth_20261212.py
（只改 v1 目录 22 个 JSON；v2 卡（20261212 目录）不改。）

两阶段落盘（GPT 第十六轮 F16-03）：`build_writeback` 先对 22 组全部完成读取、
字段和映射校验，在内存中生成全部目标内容；全部通过后 `apply_writeback`
才落盘。中途任一组校验失败时不写任何文件，不留半套结果
（见 code/test_writeback_manual_truth.py 故障注入测试）。
落盘阶段（`apply_writeback`）：先写全部临时文件（权限与原文件一致），
再逐组原子替换；替换中途失败时用备份恢复已替换的文件。注意：这仍不是
跨 22 个文件的真正事务——备份恢复只覆盖替换阶段的失败，进程被 SIGKILL
杀掉时无法回滚；幂等重跑可续做。

组 confidence 取法：取重复/胜负判定本身的置信度，不取可明确排除项的
置信度（CG012/CG013：CE096/CE100 置信度“中”、CE104“高”，组记“中”）。

校验一律用显式 `_require` 抛 ValueError，不用 `assert`（`python -O`
会剥掉 assert；GPT 第十六轮双查 Y-4/中-2）。
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
V1_DIR = _PROJECT_ROOT / "qa/stitch_pilot/conflict_evidence_cards_20261210"

ANNOTATOR = "Gimi（Gemini）"
ANNOTATED_AT = "2026-12-12"

# gid -> (verdict, winner_ce, duplicate_ces, confidence, review_model, review_round, per_ce, note)
WRITEBACK = {
    "CG001": ("合法连接", "CE003", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE003": "胜者", "CE005": "非胜者"},
              "CE003 唯一胜者：GA096 与 GA097 在重叠区完全共线重合为同一条物理外框线，"
              "covered_by cover_a=1.000，dist=0.0、切线差 0.0；CE005 错连右侧另一条独立内框线 GA101，"
              "dist=1.625、relation=none。"),
    "CG002": ("合法连接", "CE004", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE004": "胜者", "CE006": "非胜者"},
              "CE004 唯一胜者：外框竖线沿 x=26074.5 穿过块边界 y=234 上下连续，GA096 与 GA097 "
              "在重叠区完全重合为同一矩形框，covered_by cover_a=1.000，dist=0.0；"
              "CE006 错连左侧平行内框线 GA101，dist=1.125、relation=none。"),
    "CG003": ("合法连接", "CE009", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE009": "胜者", "CE008": "非胜者"},
              "CE009 唯一胜者：GA100 与 GA101 在重叠区完全重合，沿 x≈26025.625 的竖直内框线"
              "跨块边界 y=234 延续，covered_by cover_a=1.000，dist=0.025；CE008 错连左侧平行"
              "外框线 GA097，dist=1.6、relation=none。"),
    "CG004": ("合法连接", "CE010", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE010": "胜者", "CE007": "非胜者"},
              "CE010 唯一胜者：GA100 沿内侧框线到块边界截断，GA101 下半段与之完全重合后穿过"
              "附着点向上闭合内框，covered_by cover_a=1.000，dist=0.025；CE007 错连右侧约 1.1 "
              "单位处的平行外围框线 GA097，dist=1.1、relation=none。"),
    "CG005": ("合法连接", "CE041", [], "高", "gemini-flash-lite-latest", "第一轮（hydrogen 503 后 fallback 一次）",
              {"CE041": "胜者", "CE043": "非胜者"},
              "CE041 唯一胜者：GA493 与 GA474 在 BX 处自然对齐平滑相接，dist=0.025，"
              "overlap_relation=covered_by cover_b=1.000；CE043 dist=1.475、relation=none。"
              "注：flash-lite 回答较简，未展开 CE043 对侧弧细节，胜者判定依据完整。"),
    "CG006": ("重复观测", None, ["CE055", "CE058"], "高", "gemini-4-hydrogen", "第二轮（v2 卡）",
              {"CE055": "无法判断", "CE058": "无法判断"},
              "CE055 与 CE058 是同一物理接续的不同观测，不二选一：③焦点放大图三条弧完全共线"
              "重合于同一条斜线，几何指标完全一致（dist=0.035、切线差 18.5°/18.4°），共享 BX "
              "与虚拟投影点；GA558 与 GA570 分别来自 T_r02_c03 和 T_r03_c03 重叠区内同一条物理导线。"
              "缺：重叠区弧段合并/去重规则，或 c03 侧对侧真实 BX 证据。"),
    "CG007": ("重复观测", None, ["CE061", "CE062"], "中", "gemini-4-hydrogen", "延后补试（第一轮双模型 503，约 12 分钟后补试一次成功）",
              {"CE061": "无法判断", "CE062": "无法判断"},
              "CE061 与 CE062 是同一物理接续的不同观测，不二选一：bx_a、虚拟投影点、距离、切线差、"
              "cover_a=1.000 完全一致；GA618 与 GA619 是相邻横向重叠块对同一条从 N15 向右上延伸的"
              "物理导线的不同观测。缺：GA618 与 GA619 在重叠区未能合并为同一条全局弧的原因及下游"
              "拼接证据（GA618 在 y≈497 处中断原因、y>534 处 GA619 的完整末端走向）。"),
    "CG008": ("无法判断", None, [], "低", "gemini-flash-lite-latest", "第一轮（hydrogen 503 后 fallback 一次）；第二轮 v2 卡复核双模型 503 未完成",
              {"CE064": "无法判断", "CE065": "无法判断"},
              "判不了：CE064 与 CE065 争夺同一 BX 点 T_r03_c03-BX-007，几何指标高度相似（距离均为 "
              "0.035，均为 covered_by，覆盖率 1.000/0.441 vs 1.000/0.248），均无对侧实体 BX、仅有"
              "虚拟投影点。缺：①对侧更大范围放大裁剪；②更明确的局部走向依据（两条分支在焦点之外的"
              "走向、哪条与 GA621 同线）。注：报告逐组表 CE064/CE065 裁决栏写“非胜者”、括号注"
              "“判不了，两候选边竞争”，此处按 §4 判不了清单与整组结论归一化为“无法判断”。"),
    "CG009": ("合法连接", "CE085", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE085": "胜者", "CE083": "非胜者", "CE084": "非胜者"},
              "CE085 唯一胜者：GA901 与 GA902 在重叠区完全重合，同一条物理线跨块延续，covered_by "
              "cover_a=1.000，dist=0.0、切线差 0.0，supporting_sources=3；CE083、CE084 均错连左侧"
              "相邻独立线条（dist=1.75/1.858、relation=none）。注：焦点处标签堆叠，胜者判定主要"
              "依据矢量示意图②与重叠关系字段。"),
    "CG010": ("重复观测", None, ["CE093", "CE095", "CE097"], "高", "gemini-4-hydrogen", "§6 复核（v2 卡）",
              {"CE093": "非胜者", "CE095": "非胜者", "CE097": "非胜者"},
              "推翻 flash-lite 第二轮“同一多分支节点 + CE095 胜者”（作废，不得采用）：hydrogen §6 "
              "复核确认焦点 [27989.8, 677.5] 度数 2，只有一条连续水平黑线直穿焦点；竖直方向 0 条真实"
              "黑线——竖直穿过焦点的是蓝色块边界框线与橙色重叠区边界线，不是物理线。GA990 与 GA992 "
              "是同一条线在上下重叠块的重复观测；GA991 是整个矩形框的完整观测，GA993 是同一矩形框"
              "的上半部分观测。CE093/CE095/CE097 全部非胜者。与 CG020/CG022/CG011 的“度数 2、"
              "重复观测”完全一致，§5 不一致 1 彻底关闭。缺：重叠区弧段合并/去重规则定唯一代表边。"),
    "CG011": ("重复观测", None, ["CE095", "CE099", "CE103"], "中", "gemini-4-hydrogen", "第一轮",
              {"CE095": "非胜者", "CE099": "无法判断", "CE103": "无法判断"},
              "GA992、GA990、GA991、GA993 实质是 4 个相邻重叠块对同一个矩形线框的不同局部/完整观测，"
              "不二选一；CE099 与 CE103 距离、切线差完全相同，仅凭图纸无法二选一。CE095 记“非胜者”："
              "GA992 与 GA990 均从焦点出发共同向左、再共同向下，均未从焦点向右侧延续，不能当向右接续"
              "的候选；但 CE095 仍是同一框的重复观测，故仍列在 duplicate_ces 里。缺：去掉标签遮挡的"
              "高对比度焦点放大原图；更关键的是重复观测去重/主弧保留规则。"),
    "CG012": ("重复观测", None, ["CE096", "CE100"], "中", "gemini-4-hydrogen", "第一轮",
              {"CE096": "无法判断", "CE100": "无法判断", "CE104": "非胜者"},
              "焦点 [27983.5, 654.2] 处物理上仅为一条竖直导线向下贯通；CE096 与 CE100 是同一物理接续"
              "在不同重叠块中的不同观测，不二选一；CE104 为同侧图块底边重影折返连接，可明确排除。"
              "缺：CE096 与 CE100 二选一的去重规则（两者对应同一物理延拓，几何指标无区分度）。"),
    "CG013": ("重复观测", None, ["CE098", "CE102"], "中", "gemini-4-hydrogen", "第一轮",
              {"CE098": "无法判断", "CE102": "无法判断", "CE104": "非胜者"},
              "焦点位于矩形框左侧一条竖直连续直线的中段，无其他分支；CE098 与 CE102 是同一物理接续"
              "在不同重叠块上的重复观测，不二选一；CE104 连接的是焦点上方同侧完全重叠的两条弧，可"
              "明确排除。缺：CE098 与 CE102 二选一的去重规则。"),
    "CG014": ("合法连接", "CE004", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE004": "胜者", "CE007": "非胜者"},
              "CE004 唯一胜者：附着点处只有一条物理线沿垂直方向上下贯通；CE007 错连左侧平行线 GA100，"
              "不在此交汇点上。"),
    "CG015": ("合法连接", "CE003", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE003": "胜者", "CE008": "非胜者"},
              "CE003 唯一胜者：附着点处只有一条连续纵向线条直穿块边界 y=234；CE008 错连右侧平行竖线"
              "GA100，未交汇于该点。"),
    "CG016": ("合法连接", "CE010", [], "高", "gemini-4-hydrogen", "第一轮",
              {"CE010": "胜者", "CE006": "非胜者"},
              "CE010 唯一胜者：附着点处实际只有 1 条连续竖直直线经过；CE006 错连右侧另一条独立平行线"
              "上的 GA096 端点，与 GA100/GA101 不交汇。"),
    "CG017": ("合法连接", "CE009", [], "高", "gemini-4-hydrogen", "第二轮（v2 卡；第一轮 flash-lite 判无法判断）",
              {"CE009": "胜者", "CE005": "非胜者"},
              "CE009 唯一胜者：③焦点放大图清晰分辨左右两条平行竖直导线，GA101 沿 x=26025.625 竖直"
              "穿过 VP:CE009 并与 GA100 完全重合，covered_by cover_a=1.000，切线差 0.0；CE005 企图从"
              "左侧竖线横向跨越到右侧竖线，属跨线错接，dist=1.625、relation=none。"),
    "CG018": ("合法连接", "CE047", [], "中", "gemini-4-hydrogen", "第一轮",
              {"CE047": "胜者", "CE043": "非胜者"},
              "CE047 唯一胜者：与 GA516 完全共线且 100% 重叠；CE043 与 GA516 无重叠、有明显横向错位"
              "与切线夹角。置信度中：CE047 与 CE043 的 missing_fields 均含 bx_b 缺失与 supporting 为空，"
              "且焦点标签堆叠致局部细节看不清；补无标签遮挡的焦点区域放大原图与矢量图可升为高。"),
    "CG019": ("重复观测", None, ["CE096", "CE098"], "高", "gemini-4-hydrogen", "第二轮（v2 卡；第一轮 flash-lite 判无法判断）",
              {"CE096": "无法判断", "CE098": "无法判断"},
              "CE096 与 CE098 是同一物理接续的不同观测，不二选一：T_r01_c06 与 T_r01_c07 在横向重叠区内"
              "于同一坐标 [27983.5, 654.2]、同一切向分别生成 BX，并与 GA990 的同一内部点形成完全共线"
              "重合的接续候选。缺：对侧（T_r02_c06 侧）真实 bx_b 支撑；重叠区弧段合并/去重规则。"),
    "CG020": ("重复观测", None, ["CE093", "CE099"], "高", "gemini-4-hydrogen", "第一轮",
              {"CE093": "无法判断", "CE099": "无法判断"},
              "CE093 与 CE099 是同一物理接续的不同观测，不二选一：焦点处仅为 1 条连续水平黑线直穿图块"
              "边界 x=27990、无分叉；T_r01_c06 与 T_r02_c06 在同一图纸坐标放置了两个 BX，并将同一条物理"
              "黑线的不同截断长度版本接续到 T_r02_c07 的 GA991 上。缺：重叠分块间的去重/优先级裁决规则"
              "或跨块主观测认定证据。"),
    "CG021": ("重复观测", None, ["CE100", "CE102"], "高", "gemini-4-hydrogen", "hydrogen 最终确认（2026-12-13）",
              {"CE100": "无法判断", "CE102": "无法判断"},
              "推翻 flash-lite 两轮的“看不清、无法判断”：③焦点放大图线条走向清晰——两条绿色全局弧"
              "（GA992/GA993）垂直向下汇入底部红色 GA991，切线均为 [-0.0, -1.0]，水平方向无分支，"
              "焦点处为纯粹纵向汇流，无分叉；GA992 与 GA993 是同一条物理线在两个横向重叠块中的重复观测，"
              "不二选一（dist=0.0、切线差 0.0、均为 through_arc、cover_b 0.990/0.996、均 bx_b 缺失、"
              "supporting=0）。hydrogen 最终确认（2026-12-13 16:01 CST，gemini-4-hydrogen，额度恢复后一次"
              "调用成功）：同意“重复观测”、度数 2，逐 CE 仍无法判断单条胜者；焦点处无“乱麻”，图①/图②"
              "均清晰，不缺更高分辨率原始拓扑数据或更大范围裁剪；置信度由中升为高。与 CG019/CG011–CG013 "
              "的“度数 2、重复观测”完全一致，§5 不一致 2 彻底关闭。仍缺：重叠区弧段合并/去重规则定唯一代表边"
              "（非图面证据问题）。另：图上看不出 GA991 闭合矩形轮廓的原始 CAD 语义（导线回路/屏蔽/护套边框/标注框线），"
              "不影响拓扑判定。（原 §6 复核为 flash-lite：hydrogen 当时 429 额度用完，置信度只记中。）"),
    "CG022": ("重复观测", None, ["CE097", "CE103"], "高", "gemini-4-hydrogen", "第一轮",
              {"CE097": "无法判断", "CE103": "无法判断"},
              "CE097 与 CE103 是上下重叠图块对同一条物理导线在 [27989.8, 677.5] 处转折进入 T_r01_c07 "
              "的不同观测，不二选一：焦点处是单一 90° 直角转折，仅见 1 条线向下延伸、1 条线向右水平延伸"
              "后折向下，无第三条线交汇。缺：图块合并/去重裁决规则（非图面裁剪证据不足）。"),
}


def _require(cond, msg):
    """显式校验（不用 assert：python -O 会剥掉 assert）。"""
    if not cond:
        raise ValueError(msg)


# 用户后续裁定覆盖层（2026-12-15 用户拍板，2026-12-16 写回；
# code/writeback_cg008_user_ruling_20261215.py 执行写回）。
# 与历史 Gimi 基线 WRITEBACK 分开登记：基线保持 2026-12-12 原样，
# 当前真值 = 基线 + 本覆盖层；被覆盖的旧值在证据卡 *_revoked 字段审计。
USER_RULING_OVERLAY = {
    "CG008": {
        "verdict": "重复观测",
        "winner_ce": None,
        "duplicate_ces": ["CE064", "CE065"],
        "confidence": "高",
        "per_ce": {"CE064": "无法判断", "CE065": "无法判断"},  # 三值契约：无法二选一，组级 verdict/duplicate_ces 表达重复观测
        "annotator": "用户拍板（2026-12-15）",
        "annotated_at": "2026-12-15",
        "note": ("用户裁定一条线 N15→IP81（超声波雷达），长度 100，"
                 "旁有覆盖物符号（圈 C 非卡扣），邻线 55 归 IP100；"
                 "CE064 为图块边缘截断残段、CE065 完整观测，"
                 "同一分支重复观测。GPT 盲审一致。"
                 "证据 qa/cg008_evidence_20261214/。"),
    },
}


def effective_truth(gid, writeback=None, overlay=None):
    """当前真值期望字段：历史基线 WRITEBACK[gid] 叠加用户裁定覆盖层。

    review_model/review_round 沿用历史基线（覆盖层未改）；其余字段
    以覆盖层为准。返回 dict，键与证据卡 manual_truth 对应字段同名。
    """
    verdict, winner, dups, conf, model, rnd, per_ce, note = \
        (writeback or WRITEBACK)[gid]
    eff = {"verdict": verdict, "winner_ce": winner,
           "duplicate_ces": list(dups), "confidence": conf,
           "review_model": model, "review_round": rnd,
           "per_ce": dict(per_ce), "note": note,
           "annotator": ANNOTATOR, "annotated_at": ANNOTATED_AT}
    ov = (USER_RULING_OVERLAY if overlay is None else overlay).get(gid)
    if ov:
        eff.update(ov)
        eff["duplicate_ces"] = list(ov["duplicate_ces"])
        eff["per_ce"] = dict(ov["per_ce"])
    # 覆盖层输出统一结构校验（2026-12-16 GPT 抽查）：per_ce 保持既有
    # 三值契约（胜者/非胜者/无法判断），overlay 出现值域外值必须失败，
    # 不得靠 CI 通过掩盖未定义枚举。
    if eff["verdict"] not in ("合法连接", "重复观测", "无法判断"):
        raise ValueError("%s effective verdict %r 不在允许值内"
                         % (gid, eff["verdict"]))
    if eff["confidence"] not in ("高", "中", "低"):
        raise ValueError("%s effective confidence %r 不在允许值内"
                         % (gid, eff["confidence"]))
    bad = set(eff["per_ce"].values()) - {"胜者", "非胜者", "无法判断"}
    if bad:
        raise ValueError("%s effective per_ce 含值域外取值：%s"
                         % (gid, sorted(bad)))
    return eff


# 写回允许的 verdict（GPT 第十六轮双查 Y-3/中-2）：只认三态，不认 options
# 里其余值（“同一多分支节点”“错误连接”也在 v2 JSON 的 options 内，必须另拦）。
ALLOWED_WRITEBACK_VERDICTS = {"合法连接", "重复观测", "无法判断"}
ALLOWED_CONFIDENCE = {"高", "中", "低"}
ALLOWED_PER_CE = {"胜者", "非胜者", "无法判断"}


def build_writeback(v1_dir, writeback, overlay=None):
    """第一阶段：全量预检 + 内存生成目标内容，不写任何文件。

    返回 (built, skipped)：built 为 {gid: (path, new_text)}（仅需改动的组），
    skipped 为已一致跳过的组。任一组校验失败即抛错，调用方不得落盘。
    """
    v1_dir = Path(v1_dir)
    gids = sorted(writeback)
    _require(len(gids) == 22, "应为 22 组，实得 %d" % len(gids))
    built, skipped = {}, []
    for gid in gids:
        verdict, winner, dups, conf, model, rnd, per_ce, note = writeback[gid]
        _require(verdict in ALLOWED_WRITEBACK_VERDICTS,
                 "%s verdict %r 不在允许值内" % (gid, verdict))
        _require(conf in ALLOWED_CONFIDENCE,
                 "%s confidence %r 不在允许值内" % (gid, conf))
        _require(isinstance(note, str) and note.strip(),
                 "%s note 为空" % gid)
        _require(isinstance(model, str) and model.strip(),
                 "%s review_model 为空" % gid)
        _require(isinstance(rnd, str) and rnd.strip(),
                 "%s review_round 为空" % gid)
        _require(isinstance(per_ce, dict),
                 "%s per_ce 应为对象" % gid)
        _require(all(isinstance(k, str) and isinstance(v, str)
                     for k, v in per_ce.items()),
                 "%s per_ce 键/值应为字符串" % gid)
        _require(set(per_ce.values()) <= ALLOWED_PER_CE,
                 "%s per_ce 含值域外取值：%s"
                 % (gid, sorted(set(per_ce.values()) - ALLOWED_PER_CE)))
        _require(isinstance(dups, list),
                 "%s duplicate_ces 应为列表" % gid)
        _require(all(isinstance(d, str) for d in dups),
                 "%s duplicate_ces 元素应为字符串" % gid)
        _require(len(dups) == len(set(dups)),
                 "%s duplicate_ces 含重复项" % gid)
        path = v1_dir / ("%s_evidence.json" % gid)
        _require(path.is_file(), "缺文件 %s" % path)
        data = json.loads(path.read_text(encoding="utf-8"))
        ce_ids = [c["continuation_id"] for c in data["continuation_edges"]]
        _require(set(per_ce) == set(ce_ids),
                 "%s per_ce 与 CE 清单不一致：%s vs %s"
                 % (gid, sorted(per_ce), ce_ids))
        if winner is not None:
            _require(winner in ce_ids,
                     "%s winner %s 不在 CE 清单" % (gid, winner))
        for d in dups:
            _require(d in ce_ids,
                     "%s duplicate %s 不在 CE 清单" % (gid, d))
        # Y-3（冷读）：结构不变式——合法连接组胜者唯一、其余全非胜者、无重复；
        # 重复观测组无胜者、duplicate_ces 非空。防不住逐字转录错，但防口径错。
        if verdict == "合法连接":
            _require(winner is not None and per_ce[winner] == "胜者",
                     "%s 合法连接组 winner 的 per_ce 不是胜者" % gid)
            _require(all(v == "非胜者" for k, v in per_ce.items()
                         if k != winner),
                     "%s 合法连接组非 winner 的 per_ce 不全是非胜者" % gid)
            _require(dups == [], "%s 合法连接组 duplicate_ces 应为空" % gid)
        if verdict == "重复观测":
            _require(winner is None and dups,
                     "%s 重复观测组 winner 应为 null 且 duplicate_ces 非空" % gid)
            _require("胜者" not in per_ce.values(),
                     "%s 重复观测组 per_ce 不得含胜者" % gid)
        if verdict == "无法判断":
            _require(winner is None and not dups,
                     "%s 无法判断组 winner 应为 null 且 duplicate_ces 为空" % gid)
            _require(all(v == "无法判断" for v in per_ce.values()),
                     "%s 无法判断组 per_ce 应全为“无法判断”" % gid)
        _require(verdict in data["manual_truth"]["options"],
                 "%s verdict %s 不在选项内" % (gid, verdict))
        new_truth = {
            "verdict": verdict,
            "options": list(data["manual_truth"]["options"]),
            "annotator": ANNOTATOR,
            "annotated_at": ANNOTATED_AT,
            "confidence": conf,
            "note": note,
            "winner_ce": winner,
            "duplicate_ces": list(dups),
            "review_model": model,
            "review_round": rnd,
            "per_ce": dict(per_ce),
        }
        old = data["manual_truth"]
        if old == new_truth:
            skipped.append(gid)
            continue
        # 用户裁定覆盖层：当前真值与 effective 期望一致（含 *_revoked
        # 审计字段在位）时跳过，不把合法覆盖当非默认真值拒绝；
        # 审计字段缺失或字段不符仍走下面拒绝覆盖路径。
        ov = (USER_RULING_OVERLAY if overlay is None else overlay).get(gid)
        if ov:
            eff = effective_truth(gid, writeback, overlay)
            if (all(old.get(k) == v for k, v in eff.items())
                    and old.get("verdict_revoked") == verdict
                    and old.get("per_ce_revoked") == dict(per_ce)
                    and old.get("annotator_revoked") == ANNOTATOR
                    and old.get("note_revoked") == note):
                skipped.append(gid)
                continue
        if old.get("verdict") not in (None, "未标注"):
            raise SystemExit("%s 已有非默认值真值，拒绝覆盖：%s" % (gid, old))
        data["manual_truth"] = new_truth
        built[gid] = (path, json.dumps(data, ensure_ascii=False, indent=1))
    return built, skipped


def apply_writeback(built):
    """第二阶段：先写全部临时文件（权限与原文件一致），再逐组原子替换。

    替换中途失败时用备份恢复已替换的文件；临时文件写失败发生在任何
    替换之前。仍不是跨 22 个文件的真正事务：进程被 SIGKILL 时无法回滚，
    靠幂等重跑续做。
    """
    tmps, backups = {}, {}
    try:
        for gid in sorted(built):
            path, new_text = built[gid]
            fd, tmp = tempfile.mkstemp(dir=str(path.parent),
                                       prefix=path.name + ".",
                                       suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(new_text)
                if path.is_file():
                    os.chmod(tmp, path.stat().st_mode & 0o777)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            tmps[gid] = tmp
        for gid in sorted(built):
            path, _ = built[gid]
            if path.is_file():
                fd, bak = tempfile.mkstemp(dir=str(path.parent),
                                           prefix=path.name + ".",
                                           suffix=".bak")
                os.close(fd)
                shutil.copyfile(path, bak)
                backups[gid] = bak
        for gid in sorted(built):
            path, _ = built[gid]
            os.replace(tmps[gid], path)
    except BaseException:
        for gid in sorted(backups):
            path, _ = built[gid]
            try:
                shutil.copyfile(backups[gid], path)
            except OSError:
                pass
        raise
    finally:
        for tmp in list(tmps.values()) + list(backups.values()):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def main():
    built, skipped = build_writeback(V1_DIR, WRITEBACK)
    apply_writeback(built)
    changed = sorted(built)
    print("写回：%d 组（%s）" % (len(changed), "、".join(changed) if changed else "无"))
    print("跳过（已一致）：%d 组（%s）" % (len(skipped), "、".join(skipped) if skipped else "无"))
    by_verdict = {}
    for gid in sorted(WRITEBACK):
        by_verdict.setdefault(effective_truth(gid)["verdict"],
                              []).append(gid)
    for v, gs in by_verdict.items():
        print("  %s：%d 组（%s）" % (v, len(gs), "、".join(gs)))


if __name__ == "__main__":
    main()
