# -*- coding: utf-8 -*-
"""R55 跨块拼接原型（2026-12-05，用户批准：先拼接后合流水线）。

小范围：tileA + T2_r02_c02 + T2_r03_c02 + T2_r03_c03（已有新链
channel_fix 结果，互有重叠，含 CZ07 五观测中的四块）。

做法（GPT 偏移分块与全图整合策略 §4/§5、完整方案复审 P0-2）：
1. 全局观测注册表：每块的弧/弧端点（交点）/卡扣眼圈节点/卡扣区/
   边界穿越点全部登记为观测（observation_id=run+tile+local id、
   整图坐标、来源 JSON 哈希）。原始观测只读，不改写。
2. 候选边：中心/端点距离只做召回；弧可归并（compatible）须叠加
   曲线级双向距离（对称 Chamfer/Hausdorff）、端点切线方向、边界
   穿越方向、同 tile 互斥与反证检查；交点（弧端点）是点、无曲线
   可比，compatible=距离 + 度数一致性（度数相等或差<=1，
   config.STITCH_JUNCTION_DEGREE_DIFF_MAX，自家审查 R55 Y-2
   2026-12-05）；分项证据逐项输出。
3. 全局对象：受约束完全连接成组（组内两两 compatible 才同组，
   不用 DSU 传递合并）；每组一个 global id + source_observations
   + merge_status 六状态（confirmed/probable/ambiguous/conflict/
   unmatched/rejected）。无真值验收前永不输出 confirmed；
   probable 不自动转 confirmed。
4. 全局图：全局交点（弧端点组）为顶点、全局弧为边；眼圈节点
   是分段点（Q9已定2026-12-05，R34改版）：投影切点进 segment
   拓扑切段建遍历顶点，挂弧登记保留。输出完整路径序列候选、
   分支终端清单、未接通清单（带原因）。不算主干（R57）。
5. 整图坐标回绘图：按 merge_status 着色（confirmed 绿/probable
   蓝/ambiguous 黄/conflict 红/unmatched 灰）。

GPT R55 第二轮复核整改（2026-12-05）：
- P0-1 BX 进全局图：BX 先关联本 tile 弧端点（associate_bx），再
  找对侧（重合 BX 或穿过该点的弧，三段式 arc_A.end→BX_A→BX_B→
  arc_B.end），双方都有有效全局弧才建 continuation edge；接续边
  进全局邻接影响路径遍历。重复弧归并与相邻段接续分开两种关系。
- P1-1 节点 compatible 加中心距离约束（node_pair_evidence，
  召回与 compatible 分开，逐项输出阈值）。
- P1-2 node_attach 改折线最近投影 + 最大关联距离，超限
  unattached 不强挂（project_point_to_polyline）。
- P1-4 路径序列状态继承组成弧/交点/接续边，输出证据链，
  未确认连接的序列不标 confirmed。

GPT a0cf9ff 独立复核整改（2026-12-05）：
- P0-1 segment 级拓扑：through_arc 内部附着处建 VirtualJunction，
  GlobalArc 按内部接续点弧长位置排序切分为 ArcSegment；接续边
  两侧附着顶点并为同一遍历顶点（局部弧端点↔BX↔对侧弧内部虚拟
  节点），不再整弧 link；路径遍历基于 segment+virtual junction，
  每子段只消费一次；接续边附两代表折线几何重叠（重复覆盖核查）。
- P1-1 接续去重身份=全局弧对+两侧附着位置（代表弧弧长 px），
  同对不同位置保留不同 relation。
- P1-3 degree 口径：local_junction_degree（弧端邻接）与
  global_topology_degree（segment 图建完后）分开，terminals 按
  最终图统计并注明口径。

GPT 第三轮独立复核整改（2026-12-05）：
- P1-4 跨 BX 全局冲突裁决：全部接续边生成后按附着位置做全局
  冲突检查（adjudicate_continuation_conflicts）——同一弧端点被
  多条互斥接续竞争、或同一弧内部同一位置（容差
  STITCH_CONT_CONFLICT_POS_TOL_PX 内）多接入时，组内 probable
  全部降 candidate（不得同时 probable，无真值不强选胜者）；
  内部附着按弧长位置区分，不同位置真实多接入不互斥；输出
  冲突组（组内 CE/证据排序/判定原因/阈值版本）。降级后只有
  probable 进 segment 拓扑遍历，序列随之更新。
- P0-2 polyline_overlap 返回覆盖区间列表+真实覆盖长度（按采样
  点间弧长累计，空隙不计），overlap_span 与 overlap_length 分开。
- P1-1 VJ 聚类改 complete-link（簇内最大位置差 <=snap），与
  _cont_pair_clusters 代表点容差同语义，不再链式扩张。
- P1-2 VJ tangent_evidence 按 continuation_id 全量输出+角差
  汇总+方向冲突状态，冲突时 VJ 降 candidate。
- P1-3 attach_global 无效输入返回 valid=False/end=None/
  fail_reason，上游不得为 invalid 附着建 CE/VJ/segment。
- P0-1 输出 arc_overlap_relations：duplicate/covered-by（含
  canonical geometry 映射）/partial_overlap（双侧重叠区间+方向
  对应+未重叠区间）；长度三指标（单路径/几何并集/来源观测
  累计）字段分开。

R2 全局卡扣区（2026-12-05，GPT R55 第二轮复核 P0-2）：
- global_zones：区几何范围（整图 bbox）/中心/类型候选/来源 tile
  与观测/原始证据（zone 结构化状态：continuation_state/stub_count
  等，与 compare_offset_pilot 同口径派生）；跨块对应先按中心距离/
  bbox 重叠召回，再以 IoU/包含比例+尺寸差+结构化状态一致性判
  compatible（候选/兼容边分开，同 tile 互斥，complete-link 成组，
  confirmed 恒 0；stub_count 只作证据不作硬门——完整方案复审
  P0-5：桩数对裁切敏感，硬等值会拆真同物）。
- 区类型候选：任一成员有眼圈节点候选或路径桩或已接续/未切断
  → clip_zone；全无 → non_path_region_suspected（连接器详图等
  非路径区误报，标排除/待确认，不建区节点、不建经区接续；
  不凭骨架复杂度建节点）。
- 区-弧关系五分类（+整弧在区内 inside_zone）：穿过/进入/离开/
  仅靠近/无关联，按全局弧代表折线相对区 bbox 的几何判定，
  enters/leaves 以折线存储点序为参照（方向证据另存）。
- 经区候选接续：真实卡扣遮挡路径时，两弧各一端终止于同一
  全局区且位于中心对侧、端切线对齐 → 「入口弧—卡扣节点—
  出口弧」候选（与 BX 接续同状态体系 candidate/probable/
  confirmed，confirmed 恒 0；区内几何未观测，本轮不进遍历，
  只登记关系与证据）。
- 眼圈节点经 zone_id 关联到全局区（associated_global_nodes）。

GPT P1-4 全面复核余项 P1 整改（2026-12-05）：
- P1-2 冲突组审计字段：每组输出逐条成员 CE 的 BX_A/BX_B、tile
  pair、两侧局部弧观测 ID、两侧全局附着坐标、竞争发生侧与局部
  来源、supporting 来源，组级汇总 bx_ids/tile_pairs（CE 新增
  tile_a/tile_b 字段）；16px 内部位置容差标定计划写 config 注释
  （跨块真值带统计，本轮不调值）。
- P1-4 polyline_overlap 回折/跳变保护：投影序列逐对检查目标
  弧长位置连续性、投影点空间距离、切向一致性（门
  STITCH_OVERLAP_TANGENT_MAX_DEG=60°，45° 骨架阶梯步进放行），
  跳变/回折（自极值退回超采样步长）拆分覆盖段并标记
  ambiguous；真实覆盖长度改覆盖区间并集测度（同一目标段多次
  投影只计一次）；relation 输出 overlap_ambiguous 标记。
- P1-5 端到端几何测试（test_stitch_continuation T23/T24/T25）：
  审计字段与顺序不变性、回折/跳变合成真值、真实 JSON 序列
  几何连续/长度守恒/交点隔离/canonical 消费/回指完整与
  JSON↔回绘图几何一致（断言查图结构与路径几何，不只计数）。

GPT 32de1444 后续复核整改（2026-12-05）：
- P0-A covered 按覆盖弧长区间拆分消费：区间内子段 consumed，
  区间外独有尾段保留拓扑/遍历/长度，覆盖区间边界建
  CanonicalJunction（CJ）共享顶点两侧切段，尾段在分界点接入
  canonical；CE 附着在尾段时不再被消费门阻断。
- P0-B endpoint_map 之外真实迁移：被覆盖端交点另有入射弧时，
  在 canonical 对应弧长位置切段建 CJ 并 union 被覆盖交点
  （端部位置 union 到 canonical 端交点），其余入射弧迁入
  canonical 遍历图；投影超容差或交点竞争未裁决时整条关系
  降级 blocked 不消费（blocked_relations），不整弧删除。
- 歧义门：overlap_ambiguous=true 的关系不得自动消费
  （covered_by/duplicate 降 blocked_ambiguous，partial 不计
  去重扣减），保留两弧待裁决。
- 路径序列构建自 main 抽为 build_path_sequences（行为不变，
  抽出后重跑 md5 不变验证），供合成拓扑直接断言序列连通性。

产物落 qa/stitch_pilot/，原始观测不可变（本脚本只读上游 JSON/PNG）。
用法：PYTHONPATH=<pylibs> python3 stitch_pilot.py

GPT 第三轮复审 P1-05（2026-12-06）入口门禁：main() 开始、读
任何拼接数据/写任何输出之前，先跑 fail-closed preflight
（preflight_tiles）：加载 eligibility manifest（默认
config.STITCH_ELIGIBILITY_MANIFEST_REL，--eligibility-manifest
可改路径、不可跳过），对请求 tile 逐项校验——manifest 存在
可解析非空、每 tile 唯一记录、status=eligible、登记的输入
JSON 路径与哈希（及骨架 PNG 路径与哈希）与实际文件一致；
任一不合格整批中止（PreflightError），不读数据、不写部分
结果。静态 TILES 只是默认请求列表，逐项强制校验，无旁路；
STITCH_USE_SPATIAL_INDEX（oracle 开关）只管候选召回，不管
门禁。注意：当前默认 manifest（65 网格块）不含 tileA/T2 偏移
块且 4 个网格基线块为 version_mismatch，故默认 TILES 14 块
会被门禁拒绝（fail-closed 预期行为，待 16 块重跑+清单重建
后才可跑）；测试用临时 manifest（code/test_stitch_preflight.py）。
"""
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import grouping_utils
import spatial_index
import semantics_q5q11
import skel_utils
import trace_tile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa" / "stitch_pilot"
PPU = config.PX_PER_UNIT

# 默认请求列表（P1-05：只是请求，main() 逐项过 preflight
# 门禁才用；不在 manifest 或非 eligible 的块会被整批拒绝）
TILES = [
    ("tileA", "qa/work_tileA/channel_fix_20261204_233711.json"),
    ("T2_r02_c02", "qa/work_T2_r02_c02/channel_fix_20261204_235927.json"),
    ("T2_r03_c02", "qa/work_T2_r03_c02/channel_fix_20261205_000021.json"),
    ("T2_r03_c03", "qa/work_T2_r03_c03/channel_fix_20261205_000035.json"),
    # 扩块验证（2026-12-05，GPT R5 顺序：CZ07 及正负样本通过后扩块
    # 验证泛化）：tileA 相邻网格块 4（2026-12-05 新跑 channel_fix，
    # 零参数改动）+ 偏移块其余 6（R54 试点已跑）。阈值不变。
    ("T_r01_c02", "qa/work_T_r01_c02/channel_fix_20261205_102418.json"),
    ("T_r01_c03", "qa/work_T_r01_c03/channel_fix_20261205_102438.json"),
    ("T_r02_c02", "qa/work_T_r02_c02/channel_fix_20261205_102454.json"),
    ("T_r02_c03", "qa/work_T_r02_c03/channel_fix_20261205_102513.json"),
    ("T2_r01_c01", "qa/work_T2_r01_c01/channel_fix_20261204_235851.json"),
    ("T2_r01_c02", "qa/work_T2_r01_c02/channel_fix_20261204_235900.json"),
    ("T2_r01_c03", "qa/work_T2_r01_c03/channel_fix_20261204_235908.json"),
    ("T2_r02_c01", "qa/work_T2_r02_c01/channel_fix_20261204_235914.json"),
    ("T2_r02_c03", "qa/work_T2_r02_c03/channel_fix_20261204_235946.json"),
    ("T2_r03_c01", "qa/work_T2_r03_c01/channel_fix_20261205_000012.json"),
]


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_in_root(root, rel):
    """相对路径 → 根目录内的绝对规范路径（GPT 第四轮 P1-07）。

    返回 (Path, None) 或 (None, 问题描述)。规则：rel 必须是非空
    str；绝对路径拒（不许绕过根目录拼接）；resolve()（跟随
    符号链接、消解 ..）后必须位于 root.resolve() 之内——用
    Path.is_relative_to 做包含校验，不用字符串前缀；符号链接
    指向根外、.. 穿越、符号链接循环（resolve 抛 RuntimeError）
    一律拒。校验通过后哈希与加载用同一已验证路径。

    symlink 策略（GPT 第五轮明确口径）：跟随符号链接，解析后
    仍在根目录内的 symlink 接受（根内正例见 preflight 测试
    s28），解析后越界的 symlink 拒（s21）；不是「任何 symlink
    均拒绝」。"""
    if not isinstance(rel, str) or not rel.strip():
        return None, f"路径为空或类型错误: {rel!r}"
    p = Path(rel)
    if p.is_absolute():
        return None, f"绝对路径不允许（须为根目录相对路径）: {rel!r}"
    try:
        root_r = Path(root).resolve()
        cand = (root_r / p).resolve()
    except Exception as e:
        return None, f"路径解析失败 {rel!r}: {type(e).__name__}: {e}"
    if not cand.is_relative_to(root_r):
        return None, (f"路径越界（解析后不在项目根目录内）: "
                      f"{rel!r} -> {cand}")
    if cand == root_r:
        return None, f"路径指向根目录本身（非文件）: {rel!r}"
    return cand, None


def _live_workspace_state(root):
    """实时工作区状态（GPT 第五轮 P1-08）：当前 HEAD、code/
    树指纹、git status 分类。任何 git 失败 error 非空，调用
    方 fail-closed。clean 分类与生成端同一口径
    （stitch_eligibility.classify_porcelain，名称只在一处
    定义）。测试可 monkeypatch 本函数模拟状态；main() 永远
    走真实 git，不接受外部注入。head 仅作排查信息记录，
    基线比较用 code 树指纹（只提交 manifest/docs 的 HEAD
    前移不应误拒）。"""
    state = {"head": None, "code_tree_sha": None,
             "dirty_tracked": [], "untracked_code": [],
             "error": None}
    try:
        import stitch_eligibility as _se
        state["head"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(root),
            capture_output=True, text=True, timeout=10,
            check=True).stdout.strip()
        state["code_tree_sha"] = subprocess.run(
            ["git", "rev-parse", "HEAD:code"], cwd=str(root),
            capture_output=True, text=True, timeout=10,
            check=True).stdout.strip()
        _porc = subprocess.run(
            ["git", "status", "--porcelain", "-unormal"],
            cwd=str(root), capture_output=True, text=True,
            timeout=10, check=True).stdout.splitlines()
        _dirty, _ucode, _n = _se.classify_porcelain(_porc)
        state["dirty_tracked"] = _dirty
        state["untracked_code"] = _ucode
    except Exception as e:
        state["error"] = "%s: %s" % (type(e).__name__, e)
    return state


def _tree_sha_of(root, rev):
    """指定 rev 的 code/ 子树指纹（P1-08 锚定冻结版本）。

    rev 非 40 位十六进制或对象不存在返回 None。测试可
    monkeypatch 本函数；main() 永远走真实 git。"""
    if not isinstance(rev, str) \
            or not re.fullmatch(r"[0-9a-fA-F]{40}", rev):
        return None
    try:
        _sha = subprocess.run(
            ["git", "rev-parse", "%s:code" % rev], cwd=str(root),
            capture_output=True, text=True, timeout=10,
            check=True).stdout.strip().lower()
        _t = subprocess.run(
            ["git", "cat-file", "-t", _sha], cwd=str(root),
            capture_output=True, text=True, timeout=10)
        return _sha if _t.returncode == 0 \
            and _t.stdout.strip() == "tree" else None
    except Exception:
        return None


def _commit_exists(root, rev):
    """本地对象库是否存在该 commit 对象（P1-09）。

    rev 非 40 位返回 False；对象缺失返回 False；git 本身
    故障（非仓库/损坏）抛 RuntimeError（双查整改：不得把
    git 故障当「对象不存在」静默退映射或跳过远程比对，
    调用方 fail-closed）。测试可 monkeypatch；main() 永远
    走真实 git。"""
    if not isinstance(rev, str) \
            or not re.fullmatch(r"[0-9a-fA-F]{40}", rev):
        return False
    _r = subprocess.run(
        ["git", "cat-file", "-t", "%s^{commit}" % rev],
        cwd=str(root), capture_output=True, text=True, timeout=10)
    if _r.returncode == 0:
        return _r.stdout.strip() == "commit"
    if "Not a valid object name" in (_r.stderr or "") \
            or "could not get object info" in (_r.stderr or ""):
        return False
    raise RuntimeError("git cat-file 故障: %s"
                       % (_r.stderr or "").strip()[:200])


def _tree_object_exists(root, tree_sha):
    """本地对象库是否存在该 tree 对象（P1-09）。

    内容寻址：树对象存在即证明该树内容被本仓库对象库
    收录（曾被某提交引用或由 write-tree 生成）；注意它只
    证明「是真树对象」，不证明来源（信任基础见
    _verify_frozen_anchor）。类型须严格为 tree（commit
    SHA 剥离不算）；对象缺失返回 False，git 故障抛
    RuntimeError（调用方 fail-closed）。"""
    if not isinstance(tree_sha, str) \
            or not re.fullmatch(r"[0-9a-fA-F]{40}", tree_sha):
        return False
    _r = subprocess.run(
        ["git", "cat-file", "-t", tree_sha], cwd=str(root),
        capture_output=True, text=True, timeout=10)
    if _r.returncode == 0:
        return _r.stdout.strip() == "tree"
    if "Not a valid object name" in (_r.stderr or "") \
            or "could not get object info" in (_r.stderr or ""):
        return False
    raise RuntimeError("git cat-file 故障: %s"
                       % (_r.stderr or "").strip()[:200])


def _verify_frozen_anchor(root, frozen_norm, frozen_tree_norm):
    """冻结版本锚定独立验证（GPT 第六轮 P1-09）。

    manifest 的 frozen_code_tree_sha 必须能被独立验证，
    二选一成立才通过（任一环节缺失/歧义/不匹配
    fail-closed）：
    (a) 本地冻结 commit 对象存在：其 :code 树指纹须等于
        frozen_code_tree_sha（对象存在时以此为准，不再
        退映射）；
    (b) 对象不存在（全新 clone 无原机本地对象）：结构化
        映射（config.COMMIT_MAPPING_REL）须为已跟踪文件
        （未跟踪的无来源映射不信任）且有唯一条目
        （local_sha=冻结版本）其 code_tree_sha 等于
        frozen_code_tree_sha；且冻结树对象须在本地对象
        库存在（内容寻址，只证明「是真树对象」）；条目
        remote_sha 为完整 40 位且该对象本地存在时，其
        :code 树须等于条目 remote_code_tree_sha（该字段
        缺失/非 40 位 → fail-closed）；remote_sha 非空但
        对象缺失（shallow/过滤克隆）默认 fail-closed，
        不静默跳过（GPT 第七轮 P2-11），仅
        config.ALLOW_UNVERIFIED_REMOTE_MAPPING 显式打开
        时降级放行并记录。条目另登记
        frozen_tree_witness_remote_sha（已核实 :code 树
        等于冻结树的远程提交，P2-10）时，见证对象存在
        必须运行时校验其 :code 树等于冻结树指纹，对象
        缺失默认拒绝、降级时单独状态「仅映射信任、未
        完成远程见证」。remote_sha 与见证均为空为纯
        映射信任路径，单独状态，同样须显式降级批准。
    信任边界（双查整改如实标注）：本锚定防的是代码漂移
    与误改（改 code+改 manifest 指纹、不改映射时必拒）；
    映射文件本身是经审查推仓的工件，能改映射并提交者
    同样能重跑产物，属仓库写权限信任域，不在本门禁
    防御范围（签名/白名单属策略层，台账排后）。
    返回 (ok, detail)。测试可 monkeypatch 本函数；main()
    永远走真实 git 与真实映射文件。"""
    try:
        if _commit_exists(root, frozen_norm):
            _t = _tree_sha_of(root, frozen_norm)
            if _t is not None and _t.lower() == frozen_tree_norm:
                return True, "本地冻结 commit 对象锚定"
            return False, ("本地冻结 commit 对象存在但其 code 树"
                           "指纹 %r 与冻结树指纹不一致" % (_t,))
        import stitch_eligibility as _se
        # 映射文件须为已跟踪文件（双查整改：未跟踪的无来源
        # 映射不得作信任根；qa/ 未跟踪在 clean 口径只计数，
        # 故在此单独钉住）。
        _trk = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--",
             config.COMMIT_MAPPING_REL], cwd=str(root),
            capture_output=True, text=True, timeout=10)
        if _trk.returncode != 0:
            return False, ("结构化映射文件未被 git 跟踪"
                           "（无来源映射不信任）: %s"
                           % config.COMMIT_MAPPING_REL)
        entries, err = _se.load_commit_mapping(root)
        if err:
            return False, "结构化映射不可用: " + err
        ent, err = _se.lookup_mapping_entry(entries, frozen_norm)
        if err:
            return False, "结构化映射无唯一条目: " + err
        if _se.normalize_sha40(ent.get("code_tree_sha")) \
                != frozen_tree_norm:
            return False, ("映射条目 code_tree_sha %r 与冻结"
                           "树指纹不一致"
                           % (ent.get("code_tree_sha"),))
        if not _tree_object_exists(root, frozen_tree_norm):
            return False, ("冻结树对象 %s 在本地对象库不存在"
                           "（无法独立验证冻结 code 树）"
                           % frozen_tree_norm)
        _allow = bool(getattr(
            config, "ALLOW_UNVERIFIED_REMOTE_MAPPING", False))
        _notes = []
        # 远程推送批次核对（GPT 第七轮 P2-11）：remote_sha
        # 非空但对象缺失（shallow/过滤克隆）不得静默跳过——
        # 默认 fail-closed，仅显式降级开关打开时放行并在
        # detail 记录降级，不得与远程校验成功同状态。
        _remote = _se.normalize_sha40(ent.get("remote_sha"))
        if _remote:
            if _commit_exists(root, _remote):
                _rt = _se.normalize_sha40(
                    ent.get("remote_code_tree_sha"))
                if not _rt:
                    return False, ("映射条目远程对象存在但缺 "
                                   "remote_code_tree_sha，无法比对")
                _actual = _tree_sha_of(root, _remote)
                if _actual is None or _actual.lower() != _rt:
                    return False, ("远程 commit 的 code 树指纹 %r "
                                   "与映射登记不一致" % (_actual,))
                _notes.append("远程批次核对通过")
            elif _allow:
                _notes.append("远程批次对象缺失，显式降级未校验")
            else:
                return False, ("映射登记远程 commit %s 但本机"
                               "对象库缺失（shallow/过滤克隆），"
                               "未显式批准降级，拒绝静默跳过"
                               % _remote)
        # 冻结树远程见证（GPT 第七轮 P2-10）：见证提交的
        # :code 树必须运行时等于冻结树指纹；对象缺失默认
        # 拒绝，显式降级时单独状态「仅映射信任、未完成
        # 远程见证」，不与见证成功混同。
        _witness = _se.normalize_sha40(
            ent.get("frozen_tree_witness_remote_sha"))
        if _witness:
            if _commit_exists(root, _witness):
                _wt = _tree_sha_of(root, _witness)
                if _wt is None or _wt.lower() != frozen_tree_norm:
                    return False, ("见证 commit 的 code 树指纹 %r "
                                   "与冻结树指纹不一致" % (_wt,))
                return True, "结构化映射+冻结树远程见证锚定" \
                    + ("（" + "；".join(_notes) + "）" if _notes else "")
            if _allow:
                return True, ("结构化映射锚定（见证对象缺失，"
                              "显式降级：仅映射信任、未完成"
                              "远程见证）") \
                    + ("（" + "；".join(_notes) + "）" if _notes else "")
            return False, ("映射登记见证 commit %s 但本机对象库"
                           "缺失，未显式批准降级，拒绝"
                           % _witness)
        if _remote:
            return True, "结构化映射+远程对象锚定（无冻结树见证）" \
                + ("（" + "；".join(_notes) + "）" if _notes else "")
        # 纯映射信任路径（P2-11 单独状态）：无远程登记、无
        # 见证登记，仅显式降级开关打开时放行。
        if _allow:
            return True, "纯映射信任路径（显式降级，无远程校验）"
        return False, ("纯映射信任路径未获显式批准"
                       "（remote_sha 与见证均为空）")
    except Exception as e:
        return False, "锚定验证异常: %s: %s" \
            % (type(e).__name__, e)


class PreflightError(RuntimeError):
    """拼接入口 eligibility 门禁失败（fail-closed，P1-05）。

    抛出时整批中止：尚未读任何拼接数据、尚未写任何输出。"""


def preflight_tiles(requested, manifest_path=None, root=None):
    """拼接入口 fail-closed 门禁（GPT 第三轮复审 P1-05，
    第四轮复审 P1-06/P1-07 补强）。

    requested=[(tile_id, rel_json), ...]。逐项校验：
    1. manifest 存在、可解析、tiles 非空；
    2. manifest 级：kind/frozen 40 位 SHA 格式、rerun_required
       必须明确 False、git_clean 必须明确 True（P1-06：dirty/
       缺字段/类型错误一律拒，正式拼接只接受 clean 清单）；
    3. 请求列表非空且 tile_id 不重复；
    4. 每 tile 在 manifest 中有且仅有一条记录；
    5. 记录 status 必须为 eligible（version_mismatch/blocked/
       incomplete/未知状态一律拒）；
    6. 请求的输入 JSON 路径与 manifest 登记 source_json 走同一
       规范化（_resolve_in_root，P1-07）：解析后必须在根目录
       内且为同一文件，文件存在且 sha256 与登记一致；../
       穿越、绝对路径、符号链接逃逸、空/类型错误一律拒；
    7. 骨架 PNG（skeleton_png/skeleton_sha256）同口径校验，
       且与 JSON 内 skeleton_final_png 解析后同一文件。
    任一不合格收集全部问题后抛 PreflightError 整批中止。
    全部通过返回 [(tile_id, rel_json, 已验证 manifest 记录),
    ...]；load_tile 加载前按记录哈希重验 JSON/PNG（P2-02
    竞态保护）并对同一相对路径独立重验路径边界。本函数只读
    manifest 与输入文件哈希，不读拼接数据内容、不写任何输出。
    """
    root = Path(root) if root is not None else ROOT
    mpath = Path(manifest_path) if manifest_path is not None else \
        (root / config.STITCH_ELIGIBILITY_MANIFEST_REL)
    if not requested:
        raise PreflightError("preflight: 请求 tile 列表为空，整批中止")
    problems = []
    req_ids = [tid for tid, _rel in requested]
    if len(set(req_ids)) != len(req_ids):
        problems.append(f"请求 tile_id 重复: {req_ids}")
    try:
        raw = mpath.read_text(encoding="utf-8")
    except Exception as e:
        raise PreflightError(
            f"preflight: eligibility manifest 不可读 {mpath}: "
            f"{type(e).__name__}: {e}，整批中止")
    try:
        man = json.loads(raw)
    except Exception as e:
        raise PreflightError(
            f"preflight: eligibility manifest 不可解析 {mpath}: "
            f"{type(e).__name__}: {e}，整批中止")
    tiles = man.get("tiles") if isinstance(man, dict) else None
    if not isinstance(tiles, list) or not tiles:
        raise PreflightError(
            f"preflight: eligibility manifest 无 tiles 或为空 "
            f"{mpath}，整批中止")
    # manifest 级版本绑定（自家审查 🟡-1，GPT P1-05 要求 3）：
    # kind/frozen 格式/rerun_required 不过关整批拒，过期清单
    # 不得放行。
    if man.get("kind") != "stitch_eligibility_manifest":
        problems.append(f"manifest kind 非 stitch_eligibility_"
                        f"manifest: {man.get('kind')!r}")
    _frozen = man.get("frozen_code_version")
    _frozen_norm = _frozen.lower() if isinstance(_frozen, str) \
        and re.fullmatch(r"[0-9a-fA-F]{40}", _frozen) else None
    if _frozen_norm is None:
        problems.append(f"manifest frozen_code_version 非 40 位"
                        f"十六进制 SHA: {_frozen!r}")
    # rerun_required 必须明确为 False（GPT 第四轮 P1-06）：缺失/
    # None/类型错误/True 一律 fail-closed，不许「非 True 即过」。
    if man.get("rerun_required") is not False:
        problems.append(f"manifest rerun_required 非明确 False: "
                        f"{man.get('rerun_required')!r}（清单已过期"
                        f"或状态不可证明，须重跑重建后才能拼接）")
    # git_clean 强制校验（GPT 第四轮 P1-06）：正式基线只接受
    # clean 工作区生成的清单；缺字段/类型错误/dirty 一律拒。
    if man.get("git_clean") is not True:
        problems.append(f"manifest git_clean 非明确 True: "
                        f"{man.get('git_clean')!r}（dirty/缺字段/"
                        f"类型错误，正式拼接只接受 clean 清单）")
    elif man.get("git_dirty_files") or \
            man.get("git_untracked_code_files"):
        problems.append(f"manifest git_clean=true 但脏文件清单"
                        f"非空: dirty={man.get('git_dirty_files')!r} "
                        f"untracked_code="
                        f"{man.get('git_untracked_code_files')!r}"
                        f"（自相矛盾）")
    # 入口实时复核（GPT 第五轮 P1-08）：不只信 manifest 历史
    # 布尔值。正式拼接前实时取当前 HEAD/code 树指纹/git
    # status：code 树指纹须与 manifest 基线 code_tree_sha
    # 一致（只提交 manifest/docs 不改变指纹，改 code 必变，
    # 解决 manifest 自引用）；已跟踪改动（manifest 自身文件
    # 一项除外——生成即改写它；其指纹锚定冻结提交防自洽
    # 绕过，见下，不放宽到其他 QA 文件）与 code/ 未跟踪
    # 一律拒；git 失败 fail-closed。
    _cts = man.get("code_tree_sha")
    _cts_norm = _cts.lower() if isinstance(_cts, str) \
        and re.fullmatch(r"[0-9a-fA-F]{40}", _cts) else None
    if _cts_norm is None:
        problems.append(f"manifest code_tree_sha 缺失或非 40 位"
                        f"十六进制 SHA: {_cts!r}（无代码基线"
                        f"标识，须重建清单）")
    # 锚定冻结版本（自家审查 🟡-2，GPT 第六轮 P1-09 改两级）：
    # manifest 的 code_tree_sha 必须等于冻结版本 code 树指纹
    # （frozen_code_tree_sha，内容寻址对象标识），且该指纹
    # 须经 _verify_frozen_anchor 独立验证（本地冻结对象或
    # 结构化映射），防止「改 code + 改 manifest 指纹」自洽
    # 绕过；全新 clone 无本地冻结对象时走映射，不再必拒。
    _ft = man.get("frozen_code_tree_sha")
    _ft_norm = _ft.lower() if isinstance(_ft, str) \
        and re.fullmatch(r"[0-9a-fA-F]{40}", _ft) else None
    if _ft_norm is None:
        problems.append(f"manifest frozen_code_tree_sha 缺失或"
                        f"非 40 位十六进制 SHA: {_ft!r}（无冻结"
                        f"版本树指纹，须重建清单）")
    elif _cts_norm is not None and _ft_norm != _cts_norm:
        problems.append(
            f"manifest code_tree_sha {_cts!r} 与冻结版本 "
            f"{_frozen!r} 的 code 树指纹（frozen_code_tree_sha "
            f"{_ft!r}）不一致")
    # 映射完整性钉住（双查整改）：manifest 须登记映射路径
    # 与生成时映射文件哈希，路径须等于 config 定义、哈希
    # 须与当前映射文件一致（映射被改而清单未重建 → 拒）。
    if man.get("commit_mapping_rel") != config.COMMIT_MAPPING_REL:
        problems.append(f"manifest commit_mapping_rel 非 "
                        f"{config.COMMIT_MAPPING_REL}: "
                        f"{man.get('commit_mapping_rel')!r}")
    _map_sha = man.get("commit_mapping_sha256")
    if not isinstance(_map_sha, str) or not _map_sha:
        problems.append(f"manifest commit_mapping_sha256 缺失: "
                        f"{_map_sha!r}（须重建清单）")
    else:
        try:
            _actual_map_sha = sha256_file(
                Path(root) / config.COMMIT_MAPPING_REL)
        except Exception as e:
            _actual_map_sha = None
            problems.append(f"映射文件不可读: {type(e).__name__}: {e}")
        if _actual_map_sha is not None \
                and _actual_map_sha != _map_sha:
            problems.append(f"映射文件哈希与 manifest 登记不符"
                            f"（映射已变更，须重建清单）: "
                            f"{_actual_map_sha} != {_map_sha}")
    if _frozen_norm is not None and _ft_norm is not None:
        _aok, _adetail = _verify_frozen_anchor(
            root, _frozen_norm, _ft_norm)
        if not _aok:
            problems.append(
                f"冻结版本锚定验证失败: {_adetail}（冻结版本 "
                f"{_frozen!r}，冻结树指纹 {_ft!r}）")
    _live = _live_workspace_state(root)
    if _live.get("error"):
        problems.append(f"入口实时 git 复核失败（fail-closed）: "
                        f"{_live['error']}")
    else:
        if _cts_norm is not None and \
                (_live.get("code_tree_sha") or "").lower() \
                != _cts_norm:
            problems.append(
                f"当前 code 树指纹 {_live.get('code_tree_sha')!r} "
                f"与 manifest 基线 code_tree_sha {_cts!r} 不一致"
                f"（代码已变更，须重建清单）")
        _man_rel = None
        try:
            _man_rel = mpath.resolve().relative_to(
                Path(root).resolve()).as_posix()
        except Exception:
            pass
        _dirty_now = []
        for _l in _live.get("dirty_tracked") or []:
            _p = _l[3:].strip().strip('"')
            if _man_rel and (_p == _man_rel
                             or _p.endswith(" -> " + _man_rel)):
                continue
            _dirty_now.append(_l)
        if _dirty_now:
            problems.append(f"当前工作区有已跟踪改动（manifest "
                            f"自身除外）: {_dirty_now}")
        if _live.get("untracked_code"):
            problems.append(f"当前工作区 code/ 下有未跟踪文件: "
                            f"{_live['untracked_code']}")
    by_id = {}
    for rec in tiles:
        if not isinstance(rec, dict) or not rec.get("tile_id"):
            problems.append(f"manifest 记录畸形（无 tile_id）: {rec!r}")
            continue
        by_id.setdefault(rec["tile_id"], []).append(rec)
    for tid, rel in requested:
        recs = by_id.get(tid)
        if not recs:
            problems.append(f"{tid}: 不在 eligibility manifest 中")
            continue
        if len(recs) > 1:
            problems.append(f"{tid}: manifest 中有 {len(recs)} 条"
                            f"记录（须唯一）")
            continue
        rec = recs[0]
        if rec.get("status") != "eligible":
            problems.append(f"{tid}: status={rec.get('status')!r} "
                            f"非 eligible，reasons={rec.get('reasons')}")
            continue
        _cv = rec.get("code_version")
        _cv_norm = _cv.lower() if isinstance(_cv, str) \
            and re.fullmatch(r"[0-9a-fA-F]{40}", _cv) else None
        if _frozen_norm is None or _cv_norm != _frozen_norm:
            problems.append(f"{tid}: 记录 code_version {_cv!r} 与 "
                            f"manifest frozen 不一致")
            continue
        if rec.get("reasons"):
            problems.append(f"{tid}: eligible 但 reasons 非空: "
                            f"{rec.get('reasons')}")
            continue
        # 路径根目录边界校验（GPT 第四轮 P1-07）：请求路径与
        # 登记路径都走同一规范化（_resolve_in_root），解析后
        # 必须在根目录内且指向同一文件；../ 穿越、绝对路径、
        # 符号链接逃逸、空/类型错误一律拒。
        jp, _perr = _resolve_in_root(root, rel)
        if jp is None:
            problems.append(f"{tid}: 请求 JSON 路径不合法: {_perr}")
            continue
        src = rec.get("source_json")
        sp_src, _serr = _resolve_in_root(root, src)
        if sp_src is None:
            problems.append(f"{tid}: manifest 登记 source_json "
                            f"不合法: {_serr}")
            continue
        if sp_src != jp:
            problems.append(f"{tid}: 请求路径 {rel} 与 manifest "
                            f"登记 source_json {src!r} 解析后不一致")
            continue
        if not jp.is_file():
            problems.append(f"{tid}: 输入 JSON 不存在: {rel}")
            continue
        want = rec.get("json_sha256")
        if not isinstance(want, str) or not want:
            problems.append(f"{tid}: manifest 缺 json_sha256 登记")
            continue
        got = sha256_file(jp)
        if got.lower() != want.lower():
            problems.append(f"{tid}: 输入 JSON 哈希不符（登记 "
                            f"{want}，实际 {got}）")
            continue
        sk, skh = rec.get("skeleton_png"), rec.get("skeleton_sha256")
        if not isinstance(sk, str) or not sk.strip() or \
                not isinstance(skh, str) or not skh.strip():
            problems.append(f"{tid}: eligible 记录缺骨架登记字段 "
                            f"skeleton_png/skeleton_sha256")
            continue
        sp, _kerr = _resolve_in_root(root, sk)
        if sp is None:
            problems.append(f"{tid}: 登记骨架路径不合法: {_kerr}")
            continue
        if not sp.is_file():
            problems.append(f"{tid}: 骨架 PNG 不存在: {sk}")
        elif sha256_file(sp).lower() != skh.lower():
            problems.append(f"{tid}: 骨架 PNG 哈希不符: {sk}")
        else:
            # 登记骨架须与 load_tile 实际读取的一致（审查 🟡-2）；
            # JSON 内 skeleton_final_png 同样须非空 str 且解析后
            # 与已验证的登记路径同一文件（P1-07：校验对象与
            # 读取对象一致）。
            try:
                _d = json.loads(jp.read_text(encoding="utf-8"))
            except Exception as e:
                problems.append(f"{tid}: 输入 JSON 不可解析: {e}")
                _d = None
            if _d is not None:
                _skn = _d.get("skeleton_final_png")
                if not isinstance(_skn, str) or not _skn.strip() or \
                        Path(_skn).is_absolute():
                    problems.append(
                        f"{tid}: JSON skeleton_final_png 为空、类型"
                        f"错误或为绝对路径: {_skn!r}")
                else:
                    try:
                        _want = (jp.parent / _skn).resolve()
                    except Exception as e:
                        problems.append(
                            f"{tid}: JSON 骨架路径解析失败: "
                            f"{_skn!r}: {type(e).__name__}: {e}")
                    else:
                        if _want != sp:
                            problems.append(
                                f"{tid}: 登记骨架 {sk} 与 JSON 实际"
                                f"骨架 {_skn!r} 不一致")
    if problems:
        raise PreflightError(
            "preflight 门禁未通过，整批中止（未读拼接数据、"
            "未写输出）:\n- " + "\n- ".join(problems))
    # 返回已验证记录（P2-02）：load_tile 加载前按登记哈希
    # 重验，防 preflight→load 之间内容被替换（竞态）。
    return [(tid, rel, by_id[tid][0]) for tid, rel in requested]


def px_to_drawing(px, py, bbox):
    x1, y1, x2, y2 = bbox
    return [x1 + px / PPU, y2 - py / PPU]


def tangent_at(points_px, at_start, k=8):
    """端点切线（像素坐标，单位向量；方向取朝弧外）。"""
    pts = points_px if at_start else points_px[::-1]
    if len(pts) < 2:
        return None
    j = min(k, len(pts) - 1)
    dx = pts[0][1] - pts[j][1]
    dy = pts[0][0] - pts[j][0]
    n = math.hypot(dx, dy)
    if n == 0:
        return None
    return [dx / n, dy / n]


def angle_deg(v1, v2, undirected=True):
    if v1 is None or v2 is None:
        return None
    c = abs(v1[0] * v2[0] + v1[1] * v2[1]) if undirected else (
        v1[0] * v2[0] + v1[1] * v2[1])
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def sample_polyline(pts, step):
    if len(pts) <= 2:
        return list(pts)
    out = [pts[0]]
    acc = 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        acc += d
        if acc >= step:
            out.append(b)
            acc = 0.0
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def curve_metrics(pa, pb):
    """两条折线（整图坐标，单位=图纸单位）的双向距离指标，换算 px。"""
    sa = sample_polyline(pa, config.STITCH_CURVE_SAMPLE_STEP_PX / PPU)
    sb = sample_polyline(pb, config.STITCH_CURVE_SAMPLE_STEP_PX / PPU)
    if not sa or not sb:
        return None
    A = np.array(sa)
    B = np.array(sb)
    d = np.sqrt(((A[:, None, :] - B[None, :, :]) ** 2).sum(-1)) * PPU
    da = d.min(axis=1)
    db = d.min(axis=0)
    chamfer = float((da.mean() + db.mean()) / 2)
    haus = float(max(da.max(), db.max()))
    overlap = float((da <= config.STITCH_CURVE_CHAMFER_MAX_PX).mean()
                    + (db <= config.STITCH_CURVE_CHAMFER_MAX_PX).mean()) / 2
    return {"chamfer_px": round(chamfer, 2), "hausdorff_px": round(haus, 2),
            "overlap_frac": round(overlap, 3),
            "n_samples_a": len(sa), "n_samples_b": len(sb)}


def px_tangent_to_drawing(t):
    """像素坐标切线（[dx, dy_图行]，y 向下）→ 图纸坐标（y 向上）。"""
    if t is None:
        return None
    return [t[0], -t[1]]


def project_point_to_polyline(pt, pts):
    """点到折线（整图坐标）的最近投影（GPT R55 第二轮复核 P1-2）。

    返回 dict：dist_units（最短距离，图纸单位）、projection（投影点）、
    segment_index（投影所在段下标，段 i 连接 pts[i]-pts[i+1]）、
    t（段内参数 0~1）、arc_length_pos_px（投影点沿折线弧长位置，px）、
    tangent_drawing（投影段方向单位向量，图纸坐标）。
    pts 少于 2 点返回 None。"""
    if len(pts) < 2:
        return None
    best = None
    cum = 0.0
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        vx, vy = bx - ax, by - ay
        seg_len = math.hypot(vx, vy)
        if seg_len == 0:
            continue
        t = ((pt[0] - ax) * vx + (pt[1] - ay) * vy) / (seg_len * seg_len)
        t = max(0.0, min(1.0, t))
        px, py = ax + t * vx, ay + t * vy
        d = math.hypot(pt[0] - px, pt[1] - py)
        if best is None or d < best["dist_units"]:
            best = {"dist_units": d, "projection": [px, py],
                    "segment_index": i, "t": t,
                    "arc_length_pos_px": (cum + t * seg_len) * PPU,
                    "tangent_drawing": [vx / seg_len, vy / seg_len]}
        cum += seg_len
    return best


def polyline_length_px(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(pts, pts[1:])) * PPU


def cum_lengths_px(pts):
    """折线各点累计弧长位置（px），与 pts 等长，首点 0。"""
    out = [0.0]
    for a, b in zip(pts, pts[1:]):
        out.append(out[-1] + math.hypot(b[0] - a[0], b[1] - a[1]) * PPU)
    return out


def point_at_arclength(pts, s_px):
    """折线弧长位置 s_px（px）处的插值点（整图坐标）。"""
    cum = cum_lengths_px(pts)
    if s_px <= 0:
        return list(pts[0])
    if s_px >= cum[-1]:
        return list(pts[-1])
    for i in range(len(pts) - 1):
        if cum[i] <= s_px <= cum[i + 1]:
            seg = cum[i + 1] - cum[i]
            t = 0.0 if seg == 0 else (s_px - cum[i]) / seg
            return [pts[i][0] + t * (pts[i + 1][0] - pts[i][0]),
                    pts[i][1] + t * (pts[i + 1][1] - pts[i][1])]
    return list(pts[-1])


def sub_polyline(pts, s0_px, s1_px):
    """折线在弧长区间 [s0_px, s1_px] 内的子折线（端点插值）。"""
    cum = cum_lengths_px(pts)
    out = [point_at_arclength(pts, s0_px)]
    for p, c in zip(pts, cum):
        if s0_px < c < s1_px:
            out.append(list(p))
    out.append(point_at_arclength(pts, s1_px))
    return out


def _densify(pts, step_units):
    """折线沿段加密采样（每 step_units 一个点，含端点）。"""
    if len(pts) < 2:
        return list(pts)
    out = [list(pts[0])]
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = int(d / step_units)
        for k in range(1, n + 1):
            t = k * step_units / d if d else 0.0
            out.append([a[0] + t * (b[0] - a[0]),
                        a[1] + t * (b[1] - a[1])])
        if out[-1] != list(b):
            out.append(list(b))
    return out


def polyline_overlap(pa, pb, tol_px=None):
    """两折线的几何重叠（GPT a0cf9ff 复核 P0-1/P1-4；GPT 第三轮
    复核 P0-2；GPT P1-4 全面复核 P1-4 回折/跳变保护）：把 pa
    采样点投影到 pb，距 pb <=tol 且切向一致的采样点视为覆盖。
    按源采样顺序把连续覆盖采样分成覆盖段，每段在目标折线上是
    一个覆盖区间；真实覆盖长度 = 各覆盖区间在目标弧长坐标上的
    并集测度（区间重叠只算一次），两段之间的未覆盖空隙不计入。
    双向各算一次。

    投影序列保护（P1-4）：源采样连续不等于目标覆盖连续，逐对
    相邻覆盖采样检查三项，任一触发即在该处拆分覆盖段并标记
    ambiguous（不把跳变/回折累计进覆盖长度）：
    - 目标弧长位置连续性：相邻投影弧长位置差超过
      采样步长+2*tol+1px（投影跳到自接近区的另一分支）→ 拆分；
    - 投影点空间距离：相邻投影点空间距超过同上界（单位换算）
      → 拆分；
    - 切向一致性：源局部方向与投影段切线方向差（方向无关）
      超过 STITCH_OVERLAP_TANGENT_MAX_DEG → 该采样点不算覆盖
      （投影落到交叉分支），记 tangent_rejects；
    - 回折：投影弧长位置自本段极值反向退回超过一个采样步长
      （源线折回重复投影同一目标段）→ 拆分。
    拆分后各段区间取并集测度，同一目标段被多次投影只计一次。

    返回字段（_on_a 指 pa 被 pb 覆盖的量，_on_b 反之）：
    - intervals_on_a_px / intervals_on_b_px：覆盖区间列表
      [[起,止],...]（目标折线弧长位置，px），无覆盖为 []；
    - overlap_length_px_on_a / _on_b：真实覆盖长度（覆盖区间
      并集测度，px）；
    - overlap_span_px_on_a / _on_b：覆盖跨度（最远两覆盖点弧长
      差，px），仅作跨度记录，不得当覆盖长度用；
    - interval_on_a_px / _on_b：兼容旧字段，= 跨度区间 [lo,hi]
      （无覆盖为 None），语义是 span 不是 length；
    - ambiguous_on_a / _on_b：投影序列出现跳变/回折/切向拒绝
      时为 True（覆盖结论存疑，下游不得当无歧义重叠用）；
    - ambiguity_on_a / _on_b：{jump_splits, foldback_splits,
      tangent_rejects} 计数。
    """
    if tol_px is None:
        tol_px = config.STITCH_CURVE_CHAMFER_MAX_PX
    tol_units = tol_px / PPU
    step_px = config.STITCH_CURVE_SAMPLE_STEP_PX
    step = step_px / PPU
    # 相邻投影弧长位置差上界：源采样步长 + 两端各 tol 的投影
    # 摆动 + 1px 取整余量（px）
    jump_max_px = step_px + 2 * tol_px + 1.0
    jump_max_units = jump_max_px / PPU
    tang_max = config.STITCH_OVERLAP_TANGENT_MAX_DEG

    def covered(src, dst):
        samples = _densify(src, step)
        # 每采样点的投影记录（覆盖与否在下方逐项判定）
        recs = []
        for i, p in enumerate(samples):
            pr = project_point_to_polyline(p, dst)
            if pr is None or pr["dist_units"] > tol_units:
                recs.append(None)
                continue
            # 源局部方向：与前一样本连线方向（首样本用后一样本）
            if i > 0:
                d = [p[0] - samples[i - 1][0], p[1] - samples[i - 1][1]]
            elif len(samples) > 1:
                d = [samples[1][0] - p[0], samples[1][1] - p[1]]
            else:
                d = [0.0, 0.0]
            dn = math.hypot(d[0], d[1])
            ang = angle_deg([d[0] / dn, d[1] / dn],
                            pr["tangent_drawing"]) if dn > 0 else None
            recs.append({"pos": pr["arc_length_pos_px"],
                         "proj": pr["projection"], "ang": ang})
        amb = {"jump_splits": 0, "foldback_splits": 0,
               "tangent_rejects": 0}
        intervals = []
        run = []          # 当前覆盖段的弧长位置列表
        run_dir = 0       # 本段投影弧长走向（+1/-1，0 未定）
        run_extreme = None

        def close_run():
            if len(run) >= 2:
                intervals.append([round(min(run), 1),
                                  round(max(run), 1)])

        prev = None       # 上一覆盖采样的投影记录
        for r in recs + [None]:
            if r is None or (r["ang"] is not None and r["ang"] > tang_max):
                if r is not None:
                    amb["tangent_rejects"] += 1
                close_run()
                run, run_dir, run_extreme, prev = [], 0, None, None
                continue
            if prev is not None:
                dpos = r["pos"] - prev["pos"]
                dproj = math.hypot(r["proj"][0] - prev["proj"][0],
                                   r["proj"][1] - prev["proj"][1])
                split = None
                if abs(dpos) > jump_max_px or dproj > jump_max_units:
                    split = "jump_splits"
                elif run_dir != 0 and run_extreme is not None:
                    retreat = (run_extreme - r["pos"]) if run_dir > 0 \
                        else (r["pos"] - run_extreme)
                    if retreat > step_px:
                        split = "foldback_splits"
                if split:
                    amb[split] += 1
                    close_run()
                    run, run_dir, run_extreme = [], 0, None
                elif run_dir == 0 and dpos != 0:
                    run_dir = 1 if dpos > 0 else -1
            run.append(r["pos"])
            if run_extreme is None:
                run_extreme = r["pos"]
            elif run_dir > 0:
                run_extreme = max(run_extreme, r["pos"])
            elif run_dir < 0:
                run_extreme = min(run_extreme, r["pos"])
            prev = r
        if not intervals:
            return [], 0.0, 0.0, None, amb
        # 真实覆盖长度 = 覆盖区间并集测度（重叠区间只算一次）
        merged = []
        for iv in sorted(intervals):
            if merged and iv[0] <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], iv[1])
            else:
                merged.append(list(iv))
        length = sum(b - a for a, b in merged)
        lo = min(iv[0] for iv in intervals)
        hi = max(iv[1] for iv in intervals)
        return intervals, round(length, 1), round(hi - lo, 1), \
            [round(lo, 1), round(hi, 1)], amb

    ivs_b, len_b, span_b, iv_b, amb_b = covered(pa, pb)
    ivs_a, len_a, span_a, iv_a, amb_a = covered(pb, pa)
    return {"overlap_length_px_on_a": len_a,
            "overlap_span_px_on_a": span_a,
            "intervals_on_a_px": ivs_a, "interval_on_a_px": iv_a,
            "overlap_length_px_on_b": len_b,
            "overlap_span_px_on_b": span_b,
            "intervals_on_b_px": ivs_b, "interval_on_b_px": iv_b,
            "ambiguous_on_a": any(amb_a.values()),
            "ambiguous_on_b": any(amb_b.values()),
            "ambiguity_on_a": amb_a, "ambiguity_on_b": amb_b,
            "tol_px": tol_px}


def attach_global(point_drawing, rep_pts):
    """把附着点（整图坐标）映射到全局弧代表折线的弧长坐标
    （GPT a0cf9ff 复核 P0-1/P1-1；GPT 第三轮复核 P1-3）：投影得
    弧长位置（px）；距弧端 <=STITCH_VJ_END_SNAP_PX 吸附为端点
    （end="a"/"b"，位置取 0/全长），否则 end="interior"。方向以
    代表折线为准，与局部观测朝向无关。

    无效输入（代表折线少于 2 点、坐标非有限、投影失败）返回
    valid=False、end=None、fail_reason，不再静默退化为端点 a
    制造假附着；上游不得为 invalid 附着建 CE/VJ/segment。"""
    def _invalid(reason):
        return {"valid": False, "end": None, "arc_length_pos_px": None,
                "point_drawing": None, "proj_dist_units": None,
                "fail_reason": reason}

    if point_drawing is None or len(point_drawing) < 2 or \
            not all(math.isfinite(v) for v in point_drawing[:2]):
        return _invalid("附着点坐标无效（空或非有限）")
    if rep_pts is None or len(rep_pts) < 2:
        return _invalid("代表折线少于 2 点，无法投影")
    if not all(math.isfinite(v) for p in rep_pts for v in p[:2]):
        return _invalid("代表折线含非有限坐标，无法投影")
    pr = project_point_to_polyline(point_drawing, rep_pts)
    if pr is None:
        return _invalid("投影失败（折线无有效段）")
    total = polyline_length_px(rep_pts)
    pos = pr["arc_length_pos_px"]
    snap = config.STITCH_VJ_END_SNAP_PX
    if pos <= snap:
        end, pos = "a", 0.0
    elif pos >= total - snap:
        end, pos = "b", total
    else:
        end = "interior"
    return {"valid": True, "arc_length_pos_px": round(pos, 1), "end": end,
            "point_drawing": [round(v, 3) for v in pr["projection"]],
            "proj_dist_units": round(pr["dist_units"], 3),
            "fail_reason": None}


def load_tile(tile_id, rel_json, expected=None,
              allow_unverified=False):
    # 与 preflight 同一已验证路径（GPT 第四轮 P1-07）：JSON 与
    # 骨架都解析后须在根目录内，越界直接抛错不读。
    # expected=preflight 已验证 manifest 记录（P2-02）：加载前
    # 重验 JSON/PNG 哈希，preflight 后内容被替换即拒（竞态）。
    # expected 缺省必须显式 allow_unverified=True（仅测试
    # oracle 用，自家审查 🟡-4），否则抛错——生产路径
    # main() 永远传 expected。
    if expected is None and not allow_unverified:
        raise ValueError("load_tile 未传 preflight 已验证记录"
                         "（expected），拒绝未验加载；测试直调"
                         "须显式 allow_unverified=True")
    jp, _perr = _resolve_in_root(ROOT, rel_json)
    if jp is None:
        raise ValueError(f"load_tile JSON 路径不合法: {_perr}")
    # 单次读：哈希与解析用同一 bytes（🟢-2，关 TOCTOU 窗口）
    _raw = jp.read_bytes()
    _jsha = hashlib.sha256(_raw).hexdigest()
    if expected is not None:
        _wj = expected.get("json_sha256")
        if not isinstance(_wj, str) or _jsha != _wj.lower():
            raise ValueError(f"load_tile JSON 哈希与 preflight "
                             f"登记不符（内容竞态）: {rel_json}")
    d = json.loads(_raw.decode("utf-8"))
    bc = d["boundary_continuation"]
    bbox = bc["tile_bbox_drawing"]
    _skn = d.get("skeleton_final_png")
    if not isinstance(_skn, str) or not _skn.strip() or \
            Path(_skn).is_absolute():
        raise ValueError(f"load_tile skeleton_final_png 为空、类型"
                         f"错误或为绝对路径: {_skn!r}")
    try:
        skel_path = (jp.parent / _skn).resolve()
    except Exception as e:
        raise ValueError(f"load_tile 骨架路径解析失败: {_skn!r}: "
                         f"{type(e).__name__}: {e}")
    if not skel_path.is_relative_to(ROOT.resolve()):
        raise ValueError(f"load_tile 骨架路径越界: {_skn!r} "
                         f"-> {skel_path}")
    _sk_raw = skel_path.read_bytes()
    _ssha = hashlib.sha256(_sk_raw).hexdigest()
    if expected is not None:
        _ws = expected.get("skeleton_sha256")
        if not isinstance(_ws, str) or _ssha != _ws.lower():
            raise ValueError(f"load_tile 骨架 PNG 哈希与 "
                             f"preflight 登记不符（内容竞态）: "
                             f"{_skn!r}")
    skel = cv2.imdecode(np.frombuffer(_sk_raw, dtype=np.uint8),
                        cv2.IMREAD_GRAYSCALE)
    assert skel is not None, skel_path
    skel = (skel > 0).astype(np.uint8)
    deg = trace_tile.neighbor_degree(skel)
    _, arcs = skel_utils.build_arc_table(skel, deg)
    return {
        "tile": tile_id, "run_id": d["run_id"], "json": d,
        "json_path": rel_json, "json_sha256": _jsha,
        "skel_path": str(skel_path.relative_to(ROOT)),
        "skel_sha256": _ssha,
        "bbox": bbox, "skel": skel, "deg": deg, "arcs": arcs,
    }


def zone_status_structured(c):
    """区状态结构化：由 channel_fix 运行数据字段推导，不用文案
    前缀比较（与 compare_offset_pilot.zone_status_structured 同
    口径，名称只在一处定义——口径一致，派生规则以 compare 为准
    本处复刻同一规则供拼接层使用）。

    continuation_state: reconnected（有 pairs_drawn）/ uncut
    （状态文案以「未切断」开头，路径经眼圈环在区外连通）/
    blocked（其余，含单侧桩/无桩未证/配对未达标）。
    pending_reason: blocked 时按桩数推导代码。
    """
    pairs = c.get("pairs_drawn") or []
    stubs = c.get("path_stubs") or []
    pend = c.get("pending") or []
    if pairs:
        state, evid = "reconnected", "pairs_drawn:%d" % len(pairs)
    elif (c.get("status") or "").startswith("未切断"):
        state, evid = "uncut", "ring_skeleton_outside_zone"
    else:
        state, evid = "blocked", "none"
    if state != "blocked":
        reason = None
    elif len(stubs) == 0:
        reason = "no_path_stub_connectivity_unproven"
    elif len(stubs) == 1:
        reason = "single_side_stub"
    else:
        reason = "pairing_below_threshold"
    return {
        "continuation_state": state,
        "stub_count": len(stubs),
        "pending_stub_count": len(c.get("pending_stubs") or []),
        "pending_reason": reason,
        "pending_reasons_raw": sorted(
            {p.get("reason", "") for p in pend if p.get("reason")}),
        "connectivity_evidence": evid,
        "status_text": c.get("status"),
    }


def make_zone_observation(run, tile, tile_bbox, channel, node_zone_ids):
    """由 channel_fix 的一条 channel 记录建卡扣区观测（整图坐标）。

    bbox_drawing 由 bbox_px + tile 整图 bbox 换算（y 翻转）；
    is_fragment=区 bbox 贴 tile 像素边（区被 tile 边界截断，
    只观测到一部分，尺寸/中心与完整观测不可直接比）。
    """
    bx, by, bw, bh = channel["bbox_px"]
    x1, y1, x2, y2 = tile_bbox
    zd = [x1 + bx / PPU, y2 - (by + bh) / PPU,
          x1 + (bx + bw) / PPU, y2 - by / PPU]
    tile_w_px = round((x2 - x1) * PPU)
    tile_h_px = round((y2 - y1) * PPU)
    margin = config.BOUNDARY_MARGIN_PX
    is_fragment = (bx <= margin or by <= margin
                   or bx + bw >= tile_w_px - margin
                   or by + bh >= tile_h_px - margin)
    # 路径桩切线（邻近路径方向证据，P0-2 第 2 条）：inventory 中
    # id 属 path_stubs 的切端点 tangent（px 坐标 y 向下）转整图
    stub_ids = set(channel["path_stubs"])
    stub_tangents = []
    for e in channel.get("inventory_cut_endpoints", []):
        if e.get("id") in stub_ids and e.get("tangent"):
            tx, ty = e["tangent"]
            stub_tangents.append([round(float(tx), 3),
                                  round(-float(ty), 3)])
    return {
        "observation_id": "%s:%s:%s" % (run, tile, channel["zone_id"]),
        "kind": "clip_zone", "tile": tile, "run_id": run,
        "local_id": channel["zone_id"],
        "drawing": [(zd[0] + zd[2]) / 2, (zd[1] + zd[3]) / 2],
        "bbox_px": [bx, by, bw, bh],
        "bbox_drawing": [round(v, 3) for v in zd],
        "w_px": bw, "h_px": bh,
        "is_fragment": bool(is_fragment),
        "has_eyelet_node": channel["zone_id"] in node_zone_ids,
        "status": channel["status"],
        "status_structured": zone_status_structured(channel),
        "n_path_stubs": len(channel["path_stubs"]),
        "n_pairs_drawn": len(channel["pairs_drawn"]),
        "path_stub_ids": list(channel["path_stubs"]),
        "stub_tangents_drawing": stub_tangents,
    }


def build_observations(t):
    """登记一 tile 的全部观测（弧/交点/眼圈节点/卡扣区/边界穿越）。"""
    run, tile, bbox = t["run_id"], t["tile"], t["bbox"]
    obs = {"arcs": [], "junctions": [], "nodes": [], "zones": [], "bx": []}
    # 特殊点（度数!=2）先按 8 连通聚簇：分支像素簇只登记一个交点
    special = {(int(y), int(x)) for y, x in zip(*np.nonzero(t["skel"] > 0))
               if int(t["deg"][y, x]) != 2}
    pix_to_jid = {}
    seen = set()
    for sp in sorted(special):
        if sp in seen:
            continue
        stack, cluster = [sp], []
        seen.add(sp)
        while stack:
            q = stack.pop()
            cluster.append(q)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (q[0] + dy, q[1] + dx)
                    if nb in special and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        jid = "%s:%s:J%03d" % (run, tile, len(obs["junctions"]) + 1)
        cy = sum(p[0] for p in cluster) / len(cluster)
        cx = sum(p[1] for p in cluster) / len(cluster)
        for p in cluster:
            pix_to_jid[p] = jid
        obs["junctions"].append({
            "observation_id": jid, "kind": "arc_endpoint",
            "tile": tile, "run_id": run,
            "local_id": jid.rsplit(":", 1)[1],
            "px": [round(cx, 1), round(cy, 1)],
            "drawing": px_to_drawing(cx, cy, bbox),
            "degree": max(int(t["deg"][p]) for p in cluster),
            "n_pixels": len(cluster),
        })
    junc_seen = pix_to_jid
    for aid, a in sorted(t["arcs"].items()):
        pts_px = a["pixels"]
        pts = [px_to_drawing(x, y, bbox) for (y, x) in pts_px]
        ends = []
        for key in ("end_a", "end_b"):
            e = a[key]
            if e is None:
                ends.append(None)
                continue
            ends.append(junc_seen.get(e))
        obs["arcs"].append({
            "observation_id": "%s:%s:ARC%03d" % (run, tile, aid),
            "kind": "arc", "tile": tile, "run_id": run,
            "local_id": "ARC%03d" % aid, "arc_id": aid,
            "length_px": a["length"], "points_drawing": pts,
            "points_px": [[int(x), int(y)] for (y, x) in pts_px],
            "end_a_junction": ends[0], "end_b_junction": ends[1],
            "tangent_a_px": tangent_at(pts_px, True),
            "tangent_b_px": tangent_at(pts_px, False),
            "bbox_drawing": [min(p[0] for p in pts), min(p[1] for p in pts),
                             max(p[0] for p in pts), max(p[1] for p in pts)],
        })
    for n in t["json"]["clip_eyelet_nodes"]:
        obs["nodes"].append({
            "observation_id": "%s:%s:%s" % (run, tile, n["node_id"]),
            "kind": "eyelet_node", "tile": tile, "run_id": run,
            "local_id": n["node_id"], "zone_id": n["zone_id"],
            "drawing": [n["x"], n["y"]], "r_px": n["r_px"],
            "coverage": n["coverage"],
            "continuity_status": n.get("continuity_status"),
            "dist_to_skeleton_px": n.get("dist_to_skeleton_px"),
        })
    node_zone_ids = {n["zone_id"] for n in t["json"]["clip_eyelet_nodes"]}
    for c in t["json"]["channels"]:
        obs["zones"].append(make_zone_observation(
            run, tile, bbox, c, node_zone_ids))
    for x in t["json"]["boundary_continuation"]["boundary_crossings"]:
        obs["bx"].append({
            "observation_id": "%s:%s:%s" % (run, tile, x["id"]),
            "kind": "boundary_crossing", "tile": tile, "run_id": run,
            "local_id": x["id"], "drawing": x["drawing"],
            "sides": x["sides"], "tangent_drawing": x["tangent_drawing"],
            "cluster_kind": x.get("cluster_kind"),
        })
    return obs


def dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


def arc_pair_evidence(a, b):
    """两弧观测的候选边证据（召回在外层做，这里算分项）。"""
    ends_a = [a["points_drawing"][0], a["points_drawing"][-1]]
    ends_b = [b["points_drawing"][0], b["points_drawing"][-1]]
    # 端点配对取较优朝向
    d_same = dist(ends_a[0], ends_b[0]) + dist(ends_a[1], ends_b[1])
    d_flip = dist(ends_a[0], ends_b[1]) + dist(ends_a[1], ends_b[0])
    flip = d_flip < d_same
    cm = curve_metrics(a["points_drawing"], b["points_drawing"])
    ta = [a["tangent_a_px"], a["tangent_b_px"]]
    tb = [b["tangent_b_px"], b["tangent_a_px"]] if flip else [
        b["tangent_a_px"], b["tangent_b_px"]]
    tang = [angle_deg(ta[0], tb[0]), angle_deg(ta[1], tb[1])]
    tang = [x for x in tang if x is not None]
    ev = {
        "endpoint_dist_sum_units": round(min(d_same, d_flip), 3),
        "flipped": flip, "curve": cm,
        "tangent_max_deg": round(max(tang), 1) if tang else None,
        "len_ratio": round(min(a["length_px"], b["length_px"])
                           / max(a["length_px"], b["length_px"]), 3),
    }
    fail = []
    if cm is None:
        fail.append("曲线采样为空")
    else:
        if cm["chamfer_px"] > config.STITCH_CURVE_CHAMFER_MAX_PX:
            fail.append("chamfer %.2f>%.1f" % (cm["chamfer_px"],
                                               config.STITCH_CURVE_CHAMFER_MAX_PX))
        if cm["hausdorff_px"] > config.STITCH_CURVE_HAUSDORFF_MAX_PX:
            fail.append("hausdorff %.2f>%.1f" % (cm["hausdorff_px"],
                                                 config.STITCH_CURVE_HAUSDORFF_MAX_PX))
        ovl = cm["overlap_frac"] * min(a["length_px"], b["length_px"])
        if ovl < config.STITCH_MIN_OVERLAP_LEN_PX:
            fail.append("重叠长度 %.0fpx<下限%d" % (ovl, config.STITCH_MIN_OVERLAP_LEN_PX))
    if ev["tangent_max_deg"] is not None and \
            ev["tangent_max_deg"] > config.STITCH_TANGENT_MAX_DEG:
        fail.append("切线差 %.1f>%.0f度" % (ev["tangent_max_deg"],
                                            config.STITCH_TANGENT_MAX_DEG))
    ev["compatible"] = not fail
    ev["fail_reasons"] = fail
    return ev


def junction_pair_evidence(a, b):
    """两交点（弧端点）观测的 compatible 证据（自家审查 R55 Y-2，
    2026-12-05）：交点是点、无曲线可比，compatible=距离
    <=STITCH_JUNCTION_TOL_UNITS 且度数一致性（度数相等或差
    <=STITCH_JUNCTION_DEGREE_DIFF_MAX）。召回在外层按距离做，
    本函数算分项并给 fail_reasons。"""
    d = dist(a["drawing"], b["drawing"])
    deg_diff = abs(a["degree"] - b["degree"])
    fail = []
    if d > config.STITCH_JUNCTION_TOL_UNITS:
        fail.append("距离 %.3f>%.1f单位" % (d, config.STITCH_JUNCTION_TOL_UNITS))
    if deg_diff > config.STITCH_JUNCTION_DEGREE_DIFF_MAX:
        fail.append("degree差%d>上限%d（%d vs %d）" % (
            deg_diff, config.STITCH_JUNCTION_DEGREE_DIFF_MAX,
            a["degree"], b["degree"]))
    return {"dist_units": round(d, 3),
            "degrees": [a["degree"], b["degree"]],
            "degree_diff": deg_diff,
            "compatible": not fail, "fail_reasons": fail}


def node_pair_evidence(a, b):
    """两眼圈节点观测的 compatible 证据（GPT R55 第二轮复核 P1-1）：
    召回（中心距离 <=STITCH_NODE_RECALL_TOL_UNITS）在外层做；
    compatible 须三项全过：中心距离 <=STITCH_NODE_COMPAT_DIST_MAX_UNITS、
    半径差 <=COMPARE_COMPAT_NODE_R_DIFF_MAX_PX、coverage 差
    <=COMPARE_COMPAT_NODE_COV_DIFF_MAX。逐项输出数值与阈值。"""
    d = dist(a["drawing"], b["drawing"])
    r_diff = abs(a["r_px"] - b["r_px"])
    cov_diff = abs(a["coverage"] - b["coverage"])
    fail = []
    if d > config.STITCH_NODE_COMPAT_DIST_MAX_UNITS:
        fail.append("中心距离 %.3f>%.1f单位" % (
            d, config.STITCH_NODE_COMPAT_DIST_MAX_UNITS))
    if r_diff > config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX:
        fail.append("半径差 %d>%dpx" % (
            r_diff, config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX))
    if cov_diff > config.COMPARE_COMPAT_NODE_COV_DIFF_MAX:
        fail.append("coverage差 %.3f>%.2f" % (
            cov_diff, config.COMPARE_COMPAT_NODE_COV_DIFF_MAX))
    return {"dist_units": round(d, 3),
            "dist_max_units": config.STITCH_NODE_COMPAT_DIST_MAX_UNITS,
            "r_diff_px": r_diff,
            "r_diff_max_px": config.COMPARE_COMPAT_NODE_R_DIFF_MAX_PX,
            "coverage_diff": round(cov_diff, 3),
            "coverage_diff_max": config.COMPARE_COMPAT_NODE_COV_DIFF_MAX,
            "compatible": not fail, "fail_reasons": fail}


def associate_bx(bx_list, arc_list):
    """BX 观测关联本 tile 局部弧端点（GPT R55 第二轮复核 P0-1）：
    每 BX 取同 tile 内弧端点（points_drawing 首/尾）距 BX 点最近
    且 <=STITCH_BX_ARC_ASSOC_TOL_UNITS 者。返回 {bx_obs_id: assoc}，
    assoc 含 arc 观测、end（"a"/"b"）、endpoint_to_bx_dist_units、
    arc_end_tangent_drawing；无关联记 arc=None 与原因。"""
    by_tile = {}
    for a in arc_list:
        by_tile.setdefault(a["tile"], []).append(a)
    out = {}
    for bx in bx_list:
        best = None
        for a in by_tile.get(bx["tile"], []):
            for end, p in (("a", a["points_drawing"][0]),
                           ("b", a["points_drawing"][-1])):
                d = dist(bx["drawing"], p)
                if d <= config.STITCH_BX_ARC_ASSOC_TOL_UNITS and \
                        (best is None or d < best[2]):
                    tang = a["tangent_a_px"] if end == "a" \
                        else a["tangent_b_px"]
                    best = (a, end, d, px_tangent_to_drawing(tang))
        if best is None:
            out[bx["observation_id"]] = {
                "arc": None, "end": None, "endpoint_to_bx_dist_units": None,
                "arc_end_tangent_drawing": None,
                "reason": "同 tile 无弧端点在 %.1f 单位内" %
                          config.STITCH_BX_ARC_ASSOC_TOL_UNITS}
        else:
            out[bx["observation_id"]] = {
                "arc": best[0], "end": best[1],
                "endpoint_to_bx_dist_units": round(best[2], 3),
                "arc_end_tangent_drawing": best[3], "reason": None}
    return out


def _cont_pos_pair(e):
    """接续边两侧附着位置（代表弧弧长 px），按全局弧 id 排序对齐：
    返回 ((gid_lo, pos_lo), (gid_hi, pos_hi))，与边的 a/b 朝向无关。"""
    pair = [(e["global_arc_a"], e["attachment_a_global"]["arc_length_pos_px"]),
            (e["global_arc_b"], e["attachment_b_global"]["arc_length_pos_px"])]
    pair.sort(key=lambda x: x[0])
    return tuple(pair)


def _cont_pair_clusters(edges):
    """接续候选按（全局弧对+两侧附着位置真容差）分簇，返回
    [(pair_key, rep_pos_pair, [edges]), ...]。

    同一弧对内按附着位置（按 gid 对齐）内容规范序排序，与簇代表
    位置双侧差均 ≤ STITCH_CONT_DEDUP_POS_TOL_PX 归同簇（真容差
    比较，非网格分桶——分桶会把跨桶边界的同位置候选拆成竞争
    候选）。BX 唯一性计数（_bx_candidate_status）与接续边全局
    去重（_merge_continuation_edges）共用此身份口径（审查 Y-1）。"""
    tol = config.STITCH_CONT_DEDUP_POS_TOL_PX
    by_pair = {}
    for e in edges:
        key = tuple(sorted([e["global_arc_a"], e["global_arc_b"]]))
        by_pair.setdefault(key, []).append(e)
    clusters = []
    for key in sorted(by_pair):
        # 内容规范序：附着位置（按 gid 对齐）→距离→bx_a，与输入序无关
        es = sorted(by_pair[key],
                    key=lambda e: (_cont_pos_pair(e)[0][1],
                                   _cont_pos_pair(e)[1][1],
                                   e["dist_units"], e["bx_a"]))
        key_clusters = []  # [(rep_positions, [edges])]
        for e in es:
            pos = _cont_pos_pair(e)
            placed = None
            for rep_pos, members in key_clusters:
                if abs(pos[0][1] - rep_pos[0][1]) <= tol and \
                        abs(pos[1][1] - rep_pos[1][1]) <= tol:
                    placed = members
                    break
            if placed is None:
                key_clusters.append((pos, [e]))
            else:
                placed.append(e)
        clusters.extend((key, rep_pos, members)
                        for rep_pos, members in key_clusters)
    return clusters


def _bx_candidate_status(cands):
    """同一 BX_A 的候选接续定状态：全部检查过的候选若唯一（按
    全局弧对+附着位置真容差聚类后，GPT a0cf9ff 复核 P1-1、审查
    Y-1）→ probable；多个 → candidate（ambiguous，不强选）；
    检查不过 → rejected。confirmed 永不输出（无真值验收）。"""
    passed = [c for c in cands if not c["fail_reasons"]]
    n_clusters = len(_cont_pair_clusters(passed))
    for c in cands:
        if c["fail_reasons"]:
            c["status"] = "rejected"
            c["status_reason"] = "; ".join(c["fail_reasons"])
        elif n_clusters == 1:
            c["status"] = "probable"
            c["status_reason"] = "双方有效弧+距离/切线检查全过且唯一候选（未真值验收，不确认）"
        else:
            c["status"] = "candidate"
            c["status_reason"] = "存在 %d 个竞争候选接续（弧对+位置），保留 ambiguous 不强选" % n_clusters


def _merge_continuation_edges(raw_edges):
    """接续边全局去重（GPT a0cf9ff 复核 P1-1，取代只按弧对去重）：
    去重身份=全局弧对+两侧附着位置（代表弧弧长 px）。同一弧对
    两侧位置均在 STITCH_CONT_DEDUP_POS_TOL_PX 内才视为同一物理
    接续合并（距离最小者为主边，其余并入 supporting，状态不一
    致取弱者）；同弧对不同位置保留为不同 relation。避免同一
    物理接续从两侧 BX 重复建平行 link，也避免把两个不同位置
    的真实接续折叠成一条。"""
    strength = {"probable": 2, "candidate": 1}
    merged = []
    for _key, _rep_pos, members in _cont_pair_clusters(raw_edges):
            members.sort(key=lambda e: (e["dist_units"], e["bx_a"]))
            main = dict(members[0])
            supporting = list(main.get("supporting", []))
            for e in members[1:]:
                supporting.append(
                    {"bx_a": e["bx_a"], "bx_b": e["bx_b"], "kind": e["kind"],
                     "tile_a": e.get("tile_a"), "tile_b": e.get("tile_b"),
                     "arc_a": e.get("arc_a"), "arc_b": e.get("arc_b"),
                     "dist_units": e["dist_units"],
                     "attachment_a_global": e["attachment_a_global"],
                     "attachment_b_global": e["attachment_b_global"]})
                supporting.extend(e.get("supporting", []))
            main["supporting"] = supporting
            weakest = min(members, key=lambda e: strength.get(e["status"], 0))
            if weakest["status"] != main["status"]:
                main["status"] = weakest["status"]
                main["status_reason"] = (
                    main.get("status_reason", "")
                    + "；同位置两侧 BX 状态不一致（probable/candidate），"
                    "取弱者 " + weakest["status"])
            merged.append(main)
    return merged


def adjudicate_continuation_conflicts(edges):
    """跨 BX 全局冲突裁决（GPT 第三轮复核 P1-4）：全部接续边生成
    （含去重合并与编号）后做全局冲突检查，补单 BX 唯一性
    （_bx_candidate_status）看不到的跨 BX 竞争——不同 BX 各自
    唯一判 probable 的接续，可能在全局图抢同一附着位置。

    附着竞争判定（按全局弧分别看）：
    - 端点附着：同一 (global_arc, end) 被 >=2 条不同接续边附着
      → 互斥竞争（一个弧端点只能接续到一处）；
    - 内部附着：同一 global_arc 上附着弧长位置差
      <=STITCH_CONT_CONFLICT_POS_TOL_PX（complete-link 聚类，与
      VJ 聚类同语义）→ 同一接入位置竞争；位置分开的真实多
      接入不互斥（不粗暴限制整弧一条）。
    端点与内部不交叉判：内部位置经 attach_global 吸附后距两端
    均 >STITCH_VJ_END_SNAP_PX，与端点位置天然分开。

    裁决：冲突组内 probable 全部降 candidate（不得同时
    probable；无真值验收不按证据强选胜者，证据排序只供人工
    复核排序）。candidate 边保持 candidate。降级边 status_reason
    追加原因并记 global_conflict 字段；全部组内边记
    conflict_group_ids（列表：一条边两端可分别在不同附着位置
    与不同边竞争、同时属多个冲突组，逐组 append 不覆盖；
    global_conflict.group_ids 与之同步全量回指，group_id 为降级
    发生组）。降级后只有 probable 进 segment 拓扑
    遍历（build_segment_topology），序列随之更新。

    invalid 附着（attach_global 的 valid=False / end=None / 弧长
    位置 None）不建声明直接跳过：上游本已把 invalid 候选记
    rejected 不进 edges，此处再防御一层，免得未来新调用方把
    invalid 边喂进来在内部聚类排序上崩。

    审计字段（GPT P1-4 全面复核 P1-2）：每组除 CE 列表外输出
    audit——逐条成员 CE 的 BX_A/BX_B（through_arc 为虚拟投影
    点）、tile pair、两侧局部弧观测 ID、两侧全局附着（端点/
    内部+弧长位置+整图坐标）、本组竞争发生侧（claim_sides）与
    该侧局部来源（局部附着端+局部弧观测+tile），以及合并入
    该 CE 的 supporting 来源（其他 BX 对同物理接续的重复
    报告）；组级另汇总 bx_ids 与 tile_pairs。让人能回图定位
    竞争源、区分"同一物理穿越点多 BX 报告"与"相邻真实穿越
    点竞争"。组构建只依赖排序后的声明集合（端点按 (弧,端)、
    内部按弧 id、成员按证据排序键含 continuation_id），输入
    edges 顺序与 tile 组合顺序变更不改变组 id/成员/原因。

    返回冲突组列表（每组：组 id、附着位置、组内 CE 列表、证据
    排序依据、审计字段、判定原因、阈值版本）；无冲突返回 []。
    edges 原地更新 status（须已有 continuation_id）。"""
    tol = config.STITCH_CONT_CONFLICT_POS_TOL_PX
    # 附着声明：(gid) -> 端点声明 {(gid,end): [(edge,side)]}
    # 与内部声明 [(pos, edge, side)]
    endpoint_claims = {}
    interior_claims = {}
    for e in edges:
        for side in ("a", "b"):
            gid = e["global_arc_" + side]
            att = e["attachment_%s_global" % side]
            if att.get("valid") is False or att.get("end") is None:
                continue  # invalid 附着不建声明（见 docstring）
            if att["end"] in ("a", "b"):
                endpoint_claims.setdefault((gid, att["end"]),
                                           []).append((e, side))
            elif att.get("arc_length_pos_px") is not None:
                interior_claims.setdefault(gid, []).append(
                    (att["arc_length_pos_px"], e, side))
    # 冲突组候选：(附着描述, [(edge, side), ...])
    raw_groups = []
    for (gid, end), claims in sorted(endpoint_claims.items()):
        if len({id(e) for e, _ in claims}) >= 2:
            raw_groups.append(({"global_arc_id": gid, "attach_kind": "endpoint",
                                "end": end}, claims))
    for gid in sorted(interior_claims):
        for cl in _vj_position_clusters(interior_claims[gid], tol):
            if len({id(e) for _, e, _ in cl}) >= 2:
                raw_groups.append((
                    {"global_arc_id": gid, "attach_kind": "interior",
                     "arc_length_pos_px": round(
                         sum(p for p, _, _ in cl) / len(cl), 1),
                     "pos_min_px": round(min(p for p, _, _ in cl), 1),
                     "pos_max_px": round(max(p for p, _, _ in cl), 1)},
                    [(e, side) for _, e, side in cl]))

    def _evidence_fields(e):
        # 证据完整度（GPT P1-4 全面复核 P1-1）：切线差缺失（None）
        # 不得当作 0°——缺失是证据不足，不是方向完美。
        missing = [k for k in ("bx_tangent_diff_deg",
                               "arc_tangent_diff_deg") if e[k] is None]
        completeness = ("complete" if not missing else
                        "missing" if len(missing) == 2 else "partial")
        return missing, completeness

    def _rank_key(e):
        # 证据排序：证据完整者在前（缺失切线排在有证据之后），
        # 再按距离小、切线差小；只供复核排序，不强选。两项切线
        # 均缺失时切线键取 inf，不伪装成 0°。
        missing, _ = _evidence_fields(e)
        diffs = [e[k] for k in ("bx_tangent_diff_deg",
                                "arc_tangent_diff_deg") if e[k] is not None]
        tang = max(diffs) if diffs else float("inf")
        return (len(missing), e["dist_units"], tang, e["continuation_id"])

    def _att_summary(att):
        att = att or {}
        return {"valid": att.get("valid"), "end": att.get("end"),
                "arc_length_pos_px": att.get("arc_length_pos_px"),
                "point_drawing": att.get("point_drawing")}

    def _audit_entry(e, sides):
        # 单条成员 CE 的审计记录（P1-2）：BX 身份、tile 对、两侧
        # 局部弧观测、两侧全局附着坐标、本组竞争发生侧及其局部
        # 来源、合并入该 CE 的 supporting 来源
        return {
            "continuation_id": e["continuation_id"],
            "kind": e.get("kind"),
            "bx_a": e.get("bx_a"), "bx_b": e.get("bx_b"),
            "bx_b_virtual_point": e.get("bx_b_virtual_point"),
            "tile_pair": [e.get("tile_a"), e.get("tile_b")],
            "local_arc_observation_ids": [e.get("arc_a"), e.get("arc_b")],
            "claim_sides": sorted(sides),
            "claim_local_sources": [
                {"side": s,
                 "local_arc_observation_id": e.get("arc_" + s),
                 "tile": e.get("tile_" + s),
                 "local_attachment": e.get("attachment_" + s)}
                for s in sorted(sides)],
            "attachment_a_global": _att_summary(
                e.get("attachment_a_global")),
            "attachment_b_global": _att_summary(
                e.get("attachment_b_global")),
            "supporting_sources": [
                {"bx_a": s.get("bx_a"), "bx_b": s.get("bx_b"),
                 "kind": s.get("kind"),
                 "tile_pair": [s.get("tile_a"), s.get("tile_b")],
                 "local_arc_observation_ids": [s.get("arc_a"),
                                               s.get("arc_b")]}
                for s in e.get("supporting", [])]}

    groups = []
    downgraded = set()
    for attach, claims in raw_groups:
        # 同一边在同组只记一次成员，但保留其全部竞争发生侧
        # （两端同弧不可能，防御去重；一 CE 可两端各在不同组）
        uniq = {}
        for e, side in claims:
            ent = uniq.setdefault(e["continuation_id"], (e, set()))
            ent[1].add(side)
        members = sorted((e for e, _ in uniq.values()), key=_rank_key)
        gid = "CG%03d" % (len(groups) + 1)
        n_prob = sum(1 for e in members if e["status"] == "probable")
        reason = (
            "同一附着位置（%s %s）被 %d 条接续边竞争（probable %d 条）："
            "跨 BX 全局冲突，无真值验收不强选，probable 全部降 "
            "candidate（不得同时 probable）" % (
                attach["global_arc_id"],
                "端点 " + attach["end"] if attach["attach_kind"] == "endpoint"
                else "内部 %.1fpx" % attach["arc_length_pos_px"],
                len(members), n_prob))
        for e in members:
            e.setdefault("conflict_group_ids", []).append(gid)
            if e["status"] == "probable":
                e["status"] = "candidate"
                e["status_reason"] = e.get("status_reason", "") + \
                    "；全局冲突裁决降级：" + reason
                e["global_conflict"] = {"group_id": gid,
                                        "group_ids": list(
                                            e["conflict_group_ids"]),
                                        "downgraded_from": "probable",
                                        "reason": reason}
                downgraded.add(e["continuation_id"])
        audit = [_audit_entry(e, uniq[e["continuation_id"]][1])
                 for e in members]
        bx_ids = set()
        tile_pairs = set()
        for a in audit:
            for k in ("bx_a", "bx_b"):
                if a[k]:
                    bx_ids.add(a[k])
            tile_pairs.add(tuple(a["tile_pair"]))
            for s in a["supporting_sources"]:
                for k in ("bx_a", "bx_b"):
                    if s[k]:
                        bx_ids.add(s[k])
                tile_pairs.add(tuple(s["tile_pair"]))
        groups.append({
            "conflict_group_id": gid,
            "attachment": attach,
            "continuation_ids": [e["continuation_id"] for e in members],
            "audit": audit,
            "bx_ids": sorted(bx_ids),
            "tile_pairs": [list(p) for p in sorted(
                tile_pairs, key=lambda p: (str(p[0]), str(p[1])))],
            "evidence_ranking": [
                {"continuation_id": e["continuation_id"],
                 "status_after": e["status"],
                 "dist_units": e["dist_units"],
                 "bx_tangent_diff_deg": e["bx_tangent_diff_deg"],
                 "arc_tangent_diff_deg": e["arc_tangent_diff_deg"],
                 "evidence_completeness": _evidence_fields(e)[1],
                 "missing_fields": _evidence_fields(e)[0]}
                for e in members],
            "ranking_basis": "证据完整度（缺失切线在后，缺失不作 0°）→ "
                             "dist_units 升序 → max(bx/arc 切线差) 升序 → "
                             "continuation_id；排序只供人工复核，不自动选胜者",
            "decision": "probable 全部降 candidate（%d 条），candidate "
                        "保持；无真值不强选" % n_prob,
            "reason": reason,
            "threshold_version": {
                "version": "P1-4 v1 (2026-12-05)",
                "endpoint_rule": "same (global_arc_id, end)",
                "interior_pos_tol_px": tol,
                "interior_cluster": "complete-link（簇内最大位置差<=tol）"}})
    # 降级后边可能又入后续冲突组：global_conflict.group_ids 同步
    # 全量回指（group_id 仍为降级发生组）
    for e in edges:
        if "global_conflict" in e:
            e["global_conflict"]["group_ids"] = list(
                e.get("conflict_group_ids", []))
    return groups


def bx_continuation_candidates(bx_list, arc_list, bx_assoc, arc_to_global,
                               tile_bboxes, global_arc_points):
    """BX 跨块接续候选（GPT R55 第二轮复核 P0-1，三段式
    arc_A.end→BX_A→BX_B→arc_B.end）：

    对每个已关联局部弧端点的 BX_A，在其他 tile 找对侧：
    (i) coincident_bx：对侧 BX_B 距 BX_A <=STITCH_BX_MATCH_TOL_UNITS
        且 BX_B 已关联弧端点 arc_B；
    (ii) through_arc：对侧 tile 覆盖 BX_A 点，其弧 arc_B 折线穿过
        BX_A 点（投影距 <=STITCH_BX_ARC_ASSOC_TOL_UNITS），BX_B 为
        虚拟投影点，arc_B 附着点可为端点或弧内部。
    对侧弧与 arc_A 同一全局弧者属重复观测归并（duplicate_covered），
    不建接续边——重复归并与相邻段接续是两种关系，分开记录。
    配对双方都有有效全局弧才建 continuation edge；记录距离/切线/
    两侧弧端切线/端点到 BX 距离/来源/判定原因。每条候选另附
    attachment_a_global/attachment_b_global：附着点映射到全局弧
    代表折线的弧长位置（px）与端点/内部判定（attach_global），
    供去重键（P1-1）与 segment 切分（P0-1）使用；global_arc_points
    为 {global_arc_id: 代表折线 points_drawing}。编号后做跨 BX
    全局冲突裁决（adjudicate_continuation_conflicts，P1-4）。
    返回 (continuation_edges, bx_pair_records, conflict_groups)；
    bx_pair_records 含全部配对记录（含 rejected/
    duplicate_covered/unmatched），供审计。"""
    tol = config.STITCH_BX_ARC_ASSOC_TOL_UNITS
    by_tile_arcs = {}
    for a in arc_list:
        by_tile_arcs.setdefault(a["tile"], []).append(a)
    bx_by_id = {b["observation_id"]: b for b in bx_list}
    raw_edges = []
    records = []
    for bx_a in bx_list:
        assoc_a = bx_assoc[bx_a["observation_id"]]
        rec = {"bx_a": bx_a["observation_id"], "tile_a": bx_a["tile"],
               "arc_a": assoc_a["arc"]["observation_id"]
               if assoc_a["arc"] else None,
               "arc_a_end": assoc_a["end"],
               "endpoint_a_to_bx_dist_units":
                   assoc_a["endpoint_to_bx_dist_units"],
               "candidates": []}
        records.append(rec)
        if assoc_a["arc"] is None:
            rec["outcome"] = "unmatched"
            rec["reason"] = assoc_a["reason"]
            continue
        ga = arc_to_global.get(assoc_a["arc"]["observation_id"])
        if ga is None:
            rec["outcome"] = "unmatched"
            rec["reason"] = "关联弧为短弧（未进全局弧），不建接续"
            continue
        cands = []
        # (i) 重合 BX
        for bx_b in bx_list:
            if bx_b["tile"] == bx_a["tile"]:
                continue
            d = dist(bx_a["drawing"], bx_b["drawing"])
            if d > config.STITCH_BX_MATCH_TOL_UNITS:
                continue
            assoc_b = bx_assoc[bx_b["observation_id"]]
            if assoc_b["arc"] is None:
                continue
            gb = arc_to_global.get(assoc_b["arc"]["observation_id"])
            if gb is None:
                continue
            if gb == ga:
                rec["candidates"].append({
                    "kind": "coincident_bx", "bx_b": bx_b["observation_id"],
                    "arc_b": assoc_b["arc"]["observation_id"],
                    "global_arc_b": gb, "dist_units": round(d, 3),
                    "outcome": "duplicate_covered",
                    "reason": "对侧弧与本侧弧同一全局弧（重复观测归并，非接续）"})
                continue
            tang_bx = angle_deg(bx_a["tangent_drawing"],
                                bx_b["tangent_drawing"])
            tang_arc = angle_deg(assoc_a["arc_end_tangent_drawing"],
                                 assoc_b["arc_end_tangent_drawing"])
            fail = []
            if tang_bx is None or tang_bx > config.STITCH_BX_TANGENT_MAX_DEG:
                fail.append("BX切线差 %s>%.0f度" % (
                    tang_bx, config.STITCH_BX_TANGENT_MAX_DEG))
            if tang_arc is None or tang_arc > config.STITCH_BX_TANGENT_MAX_DEG:
                fail.append("弧端切线差 %s>%.0f度" % (
                    tang_arc, config.STITCH_BX_TANGENT_MAX_DEG))
            cands.append({
                "kind": "coincident_bx", "bx_a": bx_a["observation_id"],
                "bx_b": bx_b["observation_id"],
                "tile_a": bx_a["tile"], "tile_b": bx_b["tile"],
                "arc_a": assoc_a["arc"]["observation_id"],
                "arc_b": assoc_b["arc"]["observation_id"],
                "global_arc_a": ga, "global_arc_b": gb,
                "attachment_a": {"end": assoc_a["end"]},
                "attachment_b": {"end": assoc_b["end"]},
                "attachment_a_global": attach_global(
                    bx_a["drawing"], global_arc_points[ga]),
                "attachment_b_global": attach_global(
                    bx_b["drawing"], global_arc_points[gb]),
                "dist_units": round(d, 3),
                "bx_tangent_diff_deg": round(tang_bx, 1)
                if tang_bx is not None else None,
                "arc_tangent_diff_deg": round(tang_arc, 1)
                if tang_arc is not None else None,
                "endpoint_a_to_bx_dist_units":
                    assoc_a["endpoint_to_bx_dist_units"],
                "endpoint_b_to_bx_dist_units":
                    assoc_b["endpoint_to_bx_dist_units"],
                "fail_reasons": fail})
        # (ii) 对侧弧穿过 BX_A 点
        for tile_b, arcs_b in by_tile_arcs.items():
            if tile_b == bx_a["tile"]:
                continue
            bb = tile_bboxes[tile_b]
            px, py = bx_a["drawing"]
            if not (bb[0] - tol <= px <= bb[2] + tol
                    and bb[1] - tol <= py <= bb[3] + tol):
                continue
            for arc_b in arcs_b:
                gb = arc_to_global.get(arc_b["observation_id"])
                if gb is None or gb == ga:
                    continue
                proj = project_point_to_polyline(
                    bx_a["drawing"], arc_b["points_drawing"])
                if proj is None or proj["dist_units"] > tol:
                    continue
                tang_bx = angle_deg(bx_a["tangent_drawing"],
                                    proj["tangent_drawing"])
                tang_arc = angle_deg(assoc_a["arc_end_tangent_drawing"],
                                     proj["tangent_drawing"])
                fail = []
                if tang_bx is None or \
                        tang_bx > config.STITCH_BX_TANGENT_MAX_DEG:
                    fail.append("BX切线差 %s>%.0f度" % (
                        tang_bx, config.STITCH_BX_TANGENT_MAX_DEG))
                if tang_arc is None or \
                        tang_arc > config.STITCH_BX_TANGENT_MAX_DEG:
                    fail.append("弧端切线差 %s>%.0f度" % (
                        tang_arc, config.STITCH_BX_TANGENT_MAX_DEG))
                nseg = len(arc_b["points_drawing"]) - 1
                if proj["segment_index"] == 0 and proj["t"] <= 0.5:
                    att_b = {"end": "a"}
                elif proj["segment_index"] == nseg - 1 and proj["t"] >= 0.5:
                    att_b = {"end": "b"}
                else:
                    att_b = {"end": "interior",
                             "arc_length_pos_px":
                                 round(proj["arc_length_pos_px"], 1),
                             "segment_index": proj["segment_index"]}
                cands.append({
                    "kind": "through_arc", "bx_a": bx_a["observation_id"],
                    "bx_b": None, "bx_b_virtual_point":
                        [round(v, 3) for v in proj["projection"]],
                    "tile_a": bx_a["tile"], "tile_b": arc_b["tile"],
                    "arc_a": assoc_a["arc"]["observation_id"],
                    "arc_b": arc_b["observation_id"],
                    "global_arc_a": ga, "global_arc_b": gb,
                    "attachment_a": {"end": assoc_a["end"]},
                    "attachment_b": att_b,
                    "attachment_a_global": attach_global(
                        bx_a["drawing"], global_arc_points[ga]),
                    "attachment_b_global": attach_global(
                        proj["projection"], global_arc_points[gb]),
                    "dist_units": round(proj["dist_units"], 3),
                    "bx_tangent_diff_deg": round(tang_bx, 1)
                    if tang_bx is not None else None,
                    "arc_tangent_diff_deg": round(tang_arc, 1)
                    if tang_arc is not None else None,
                    "endpoint_a_to_bx_dist_units":
                        assoc_a["endpoint_to_bx_dist_units"],
                    "endpoint_b_to_bx_dist_units": None,
                    "fail_reasons": fail})
        # 无效附着不得建 CE/VJ/segment（GPT 第三轮复核 P1-3）：
        # attach_global 失败的候选直接记 fail 拒掉
        for c in cands:
            for side in ("a", "b"):
                att = c["attachment_%s_global" % side]
                if not att.get("valid", True):
                    c["fail_reasons"].append(
                        "附着映射无效（%s侧）：%s" % (side, att["fail_reason"]))
        _bx_candidate_status(cands)
        rec["candidates"].extend(
            {k: v for k, v in c.items() if k != "fail_reasons"}
            for c in cands)
        rec["outcome"] = ("continuation" if any(
            c["status"] in ("probable", "candidate") for c in cands)
            else "unmatched")
        if rec["outcome"] == "unmatched" and not rec["candidates"]:
            rec["reason"] = "对侧无重合 BX 且无弧穿过该点"
        elif rec["outcome"] == "unmatched":
            rec["reason"] = "对侧均为重复观测（同一全局弧）或被拒，无接续边"
        # 非 rejected 候选全部入 raw_edges，去重统一在全局按
        # 弧对+附着位置做（P1-1），不在单 BX 内先行折叠
        for c in cands:
            if c["status"] != "rejected":
                c["supporting"] = []
                raw_edges.append(c)
    # 全局去重：同一弧对+同附着位置只留一条边（P1-1）
    edges = _merge_continuation_edges(raw_edges)
    # 接续边编号（内容规范序：全局弧对→附着位置→BX_A）
    edges.sort(key=lambda e: (tuple(sorted([e["global_arc_a"],
                                             e["global_arc_b"]])),
                              _cont_pos_pair(e)[0][1],
                              _cont_pos_pair(e)[1][1],
                              e["bx_a"]))
    for i, e in enumerate(edges):
        e["continuation_id"] = "CE%03d" % (i + 1)
    # 跨 BX 全局冲突裁决（GPT 第三轮复核 P1-4）：全部接续边生成
    # 后按附着位置查全局竞争，冲突组内 probable 降 candidate；
    # 降级后 segment 拓扑与序列只消费 probable，随之更新
    conflict_groups = adjudicate_continuation_conflicts(edges)
    return edges, records, conflict_groups


def content_sort_key(item):
    """内容规范序（自家审查 R55 Y-1，2026-12-05）：整图坐标→tile→
    observation_id，与 compare_offset_pilot.candidate_groups 同
    口径（x、y、tile、obs_id），使成组结果与输入排列无关。
    点观测（节点/交点）用 drawing 点；弧观测用 bbox+排序后两端点
    （方向无关）+弧长；observation_id 只作最后 tiebreak。"""
    tile = item.get("tile", "")
    oid = item.get("observation_id", "")
    if "drawing" in item:
        x, y = item["drawing"]
        return (x, y, tile, oid)
    if "points_drawing" in item:
        pts = item["points_drawing"]
        ends = sorted([pts[0], pts[-1]])
        bb = item.get("bbox_drawing") or [
            min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts)]
        return (bb[0], bb[1], bb[2], bb[3],
                ends[0][0], ends[0][1], ends[1][0], ends[1][1],
                item.get("length_px", 0), tile, oid)
    return (tile, oid)


def constrained_groups(items, compat):
    """完全连接受约束成组：成组前按内容规范序排序（见
    content_sort_key），新成员须与组内全员 compatible 才入组；
    成组本体与 compare_offset_pilot 共用 grouping_utils（名称只
    在一处定义）。返回 (groups, conflict_pairs)，下标均为 items
    原下标；组序按规范序首成员、组内成员按规范序。items 为观测
    列表，compat(i,j)->bool。"""
    order = sorted(range(len(items)),
                   key=lambda i: content_sort_key(items[i]))
    groups, where = grouping_utils.complete_link_groups(order, compat)
    # 冲突对：compatible 却未同组（被第三者挡住），或同 tile 互斥
    conflicts = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if where[i] != where[j] and compat(i, j):
                conflicts.append((i, j))
    return groups, conflicts


def group_status(members, items, conflict_idx, competing):
    tiles = [items[i]["tile"] for i in members]
    if len(set(tiles)) != len(tiles):
        return "conflict", "同 tile 多观测同组（互斥违反）"
    if len(members) == 1:
        return "unmatched", "无跨块对应观测"
    if any(i in competing for i in members):
        return "ambiguous", "成员存在竞争候选（可与组外观测 compatible）"
    return "probable_match", "两两 compatible 且无竞争候选（未真值验收，不确认）"


def _vj_position_clusters(items, snap):
    """同弧内部附着位置聚类（GPT 第三轮复核 P1-1）：complete-link
    约束——新位置与簇内最小位置（排序后首个）差 <=snap 才入簇，
    即簇内任意两位置差 <=snap，与 _cont_pair_clusters 的代表点
    容差同语义；不再用相邻点链式聚类（0/15/30、snap=16 时旧法
    会链成跨度 30 的超容差大簇）。items 为 (pos, ...) 元组列表，
    先按 pos 排序；返回簇列表（每簇为 items 子列表）。"""
    clusters = []
    for it in sorted(items, key=lambda x: x[0]):
        if clusters and it[0] - clusters[-1][0][0] <= snap:
            clusters[-1].append(it)
        else:
            clusters.append([it])
    return clusters


def build_segment_topology(global_arcs, global_junctions, continuation_edges,
                           canonical_map=None, node_cuts=None):
    """segment 级拓扑（GPT a0cf9ff 复核 P0-1）：

    - probable 接续边在弧内部附着处建 VirtualJunction（记录来源
      BX、投影弧长位置、方向证据、状态）；同弧多内部接续点按
      弧长位置排序切分。
    - GlobalArc 切分为 ArcSegment（保留源弧 ID、原始弧长区间、
      几何来源 rep 观测）；每子段只被路径序列消费一次。
    - 接续关系连接"局部弧端点↔BX↔对侧弧内部虚拟节点"：probable
      边两侧附着顶点并为同一遍历顶点，不再整弧 link。
    - 每条接续边计算两代表折线的几何重叠（polyline_overlap），
      供重复覆盖核查（不重复累计）。

    拓扑消费门（GPT P1-4 全面复核 P0-1/P0-2/P0-3）——状态标签
    不代替拓扑隔离，以下三类不得连接遍历图：
    - P0-1：CE 任一内部附着 VJ 为 candidate（切线证据冲突/缺失）
      → 该 CE 拓扑消费降级（topology_status=candidate），不 union、
      不进 seg_adj，未连接端点与阻断原因入 topology_blocked；
    - P0-3：CE 任一侧顶点为 ambiguous/conflict 全局交点 → 同上
      降级；且子段端落在 ambiguous/conflict 交点时取独立遍历
      顶点（每子段端一个），不经该交点把多条线并成正式顶点，
      只有 probable_match/unmatched 交点允许连接；
    - P0-2/P0-A：canonical_map 中被覆盖弧按覆盖弧长区间消费
      ——区间内子段标记 canonical_consumed，不进遍历/邻接/
      度数，几何由 canonical 区间承载；区间外独有尾段保留
      遍历与长度（covered_arc_tail），在覆盖区间边界经
      CanonicalJunction（CJ）共享顶点接入 canonical（两侧同
      位置切段）。被覆盖端交点另有入射弧时按消费映射的
      endpoint_migrations 切段/union 迁移入射关系（P0-B）；
      无法安全迁移的关系已在消费映射阶段降级 blocked，不进
      本函数。CE 附着位置落入被覆盖区间才记 topology_status=
      canonical_consumed 不 union，附着在尾段的 CE 正常消费。
      partial_overlap 低质量侧重叠区间计入子段 overlap_
      duplicate_length_px，长度按去重口径扣减。
    node_cuts（Q9已定2026-12-05，卡扣分段点）：{gid: [(pos_px,
    global_node_id)]} 眼圈节点在弧上的投影切点。切点进 cuts_by_arc
    建遍历顶点（顶点 id=global_node_id，度数2保留不合并）；距弧端
    <=snap 不切（节点在端点）；与既有 VJ/CJ 切点在 snap 内重合时
    union 到既有顶点不重复切段。缺省 None 时行为与旧版一致。

    返回 dict：virtual_junctions / canonical_junctions /
    arc_segments / seg_adj /
    vertex_members（遍历顶点→成员 GJ/VJ id 列表）/
    vertex_degree（遍历顶点→入射子段端数）/
    edge_vertices（continuation_id→[vertex_a, vertex_b] 原始顶点）/
    topology_blocked（被拓扑消费门阻断的 CE 及原因/端点）/
    node_cut_vertices（实际建切点的眼圈节点清单）。"""
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    snap = config.STITCH_VJ_END_SNAP_PX
    gj_status = {g["global_junction_id"]: g.get("merge_status")
                 for g in global_junctions}
    gj_blocked = {gid for gid, st in gj_status.items()
                  if st in ("ambiguous", "conflict")}
    canonical_map = canonical_map or {"covered": {},
                                      "partial_duplicate_intervals": {},
                                      "canonical_of": {}}
    covered_arcs = canonical_map.get("covered", {})
    partial_dup = canonical_map.get("partial_duplicate_intervals", {})

    def side_vertex(ce, side):
        """接续边一侧的原始顶点：端点附着→全局交点，内部附着→
        待建虚拟节点（先返回 ("VJ", gid, pos, cid, side) 占位，
        带接续边 id 与侧别，供聚类后按显式映射解析，见 Y-1）。"""
        gid = ce["global_arc_" + side]
        att = ce["attachment_%s_global" % side]
        if att["end"] == "interior":
            return ("VJ", gid, att["arc_length_pos_px"],
                    ce["continuation_id"], side)
        ga = ga_by_id[gid]
        return ga["end_a_global_junction"] if att["end"] == "a" \
            else ga["end_b_global_junction"]

    # ---- VirtualJunction：同弧内部附着位置聚簇 ----
    vj_cands = {}  # gid -> [(pos, ce, side)]
    edge_vertices = {}
    for ce in continuation_edges:
        if ce["status"] != "probable":
            continue
        va, vb = side_vertex(ce, "a"), side_vertex(ce, "b")
        edge_vertices[ce["continuation_id"]] = [va, vb]
        for side, v in (("a", va), ("b", vb)):
            if isinstance(v, tuple):
                vj_cands.setdefault(v[1], []).append((v[2], ce, side))
    virtual_junctions = []
    vj_of = {}  # (gid, cluster_idx) -> vj id；另建 pos->vj 查询
    vj_lookup = {}  # gid -> [(pos, vj_id)]
    vj_attach_map = {}  # (gid, pos, cid, side) -> vj_id：聚类归属显式
    # 映射（审查 Y-1），占位顶点按此解析，不再按最近簇均值猜
    for gid in sorted(vj_cands):
        # complete-link 聚类（P1-1）：簇内最大位置差 <=snap
        clusters = _vj_position_clusters(vj_cands[gid], snap)
        rep_pts = ga_by_id[gid]["points_drawing"]
        for cl in clusters:
            pos = round(sum(p for p, _, _ in cl) / len(cl), 1)
            vid = "VJ%03d" % (len(virtual_junctions) + 1)
            for p, ce, side in cl:
                vj_attach_map[(gid, p, ce["continuation_id"],
                               side)] = vid
            ces = sorted({ce["continuation_id"] for _, ce, _ in cl})
            bxs = sorted({ce["bx_a"] for _, ce, _ in cl})
            # 切线证据按 continuation_id 全量输出（P1-2），不再只取
            # 簇内第一条 CE；任一角差超 STITCH_BX_TANGENT_MAX_DEG
            # 记方向冲突，VJ 降 candidate
            ce_by_cid = {}
            for _, ce, _ in cl:
                ce_by_cid[ce["continuation_id"]] = ce
            ev_list = [{"continuation_id": cid,
                        "bx_tangent_diff_deg":
                            ce_by_cid[cid]["bx_tangent_diff_deg"],
                        "arc_tangent_diff_deg":
                            ce_by_cid[cid]["arc_tangent_diff_deg"]}
                       for cid in ces]
            bx_diffs = [e["bx_tangent_diff_deg"] for e in ev_list
                        if e["bx_tangent_diff_deg"] is not None]
            arc_diffs = [e["arc_tangent_diff_deg"] for e in ev_list
                         if e["arc_tangent_diff_deg"] is not None]
            all_diffs = bx_diffs + arc_diffs
            conflict = any(d > config.STITCH_BX_TANGENT_MAX_DEG
                           for d in all_diffs) or \
                len(all_diffs) < 2 * len(ev_list)
            vj_status = "candidate" if conflict else "probable"
            virtual_junctions.append({
                "virtual_junction_id": vid, "global_arc_id": gid,
                "arc_length_pos_px": pos,
                "cluster_max_pos_diff_px": round(
                    max(p for p, _, _ in cl) - min(p for p, _, _ in cl), 1),
                "point_drawing": [round(v, 3) for v in
                                  point_at_arclength(rep_pts, pos)],
                "source_bx": bxs, "continuation_ids": ces,
                "tangent_evidence": {
                    "per_continuation": ev_list,
                    "bx_tangent_diff_deg_max": max(bx_diffs)
                    if bx_diffs else None,
                    "bx_tangent_diff_deg_min": min(bx_diffs)
                    if bx_diffs else None,
                    "arc_tangent_diff_deg_max": max(arc_diffs)
                    if arc_diffs else None,
                    "arc_tangent_diff_deg_min": min(arc_diffs)
                    if arc_diffs else None,
                    "tangent_diff_deg_mean": round(
                        sum(all_diffs) / len(all_diffs), 2)
                    if all_diffs else None,
                    "direction_conflict": conflict},
                "status": vj_status,
                "status_reason": "簇内切线证据方向冲突（角差超 %.0f 度或证据缺失），降 candidate" % config.STITCH_BX_TANGENT_MAX_DEG
                if conflict else
                "through_arc 内部投影接续（未真值验收，不确认）",
            })
            vj_lookup.setdefault(gid, []).append((pos, vid))
    # 占位顶点解析为 VJ id：查聚类时记录的显式映射（审查 Y-1；
    # 旧法按最近簇均值解析，附着位置可误配到相邻簇的 VJ）。
    # 映射缺失说明占位未入聚类（程序错误），KeyError 暴露，不静默猜
    def resolve(v):
        if not isinstance(v, tuple):
            return v
        _, gid, pos, cid, side = v
        return vj_attach_map[(gid, pos, cid, side)]

    for cid, (va, vb) in edge_vertices.items():
        edge_vertices[cid] = [resolve(va), resolve(vb)]

    # ---- CanonicalJunction：覆盖区间边界与端点迁移切点 ----
    # （GPT 32de1444 复核 P0-A/P0-B）消费映射已预验证迁移清单，
    # 此处建 CJ 共享顶点：区间边界在被覆盖弧与 canonical 弧两侧
    # 同位置切段，独有尾段经 CJ 接入 canonical；端点内部迁移在
    # canonical 对应位置切段并把被覆盖交点 union 到 CJ，其余
    # 入射弧随之迁入 canonical 遍历图；端部迁移直接 union 到
    # canonical 端交点。CJ 切点与既有 VJ 位置在 snap 内重合时
    # union 到该 VJ 不重复切段（切段时处理）。
    canonical_junctions = []
    cj_cuts = {}  # gid -> [(pos, cj_id)]
    cj_unions = []  # (vertex_x, vertex_y)

    def _new_cj(kind, cov_gid, can_gid, cov_pos, can_pos):
        cid = "CJ%03d" % (len(canonical_junctions) + 1)
        canonical_junctions.append({
            "canonical_junction_id": cid, "kind": kind,
            "covered_arc": cov_gid, "canonical_arc": can_gid,
            "covered_pos_px": cov_pos, "canonical_pos_px": can_pos,
            "point_drawing": [round(v, 3) for v in point_at_arclength(
                ga_by_id[can_gid]["points_drawing"], can_pos)],
            "status": "probable",
            "status_reason": "canonical 覆盖区间边界/端点迁移切点"
                             "（GPT 32de1444 复核 P0-A/P0-B，"
                             "未真值验收）"})
        return cid

    for cov_gid in sorted(covered_arcs):
        cov = covered_arcs[cov_gid]
        can_gid = cov["canonical_arc"]
        for bm in cov.get("boundary_migrations", []):
            cid = _new_cj("interval_boundary", cov_gid, can_gid,
                          bm["covered_pos_px"], bm["canonical_pos_px"])
            cj_cuts.setdefault(cov_gid, []).append(
                (bm["covered_pos_px"], cid))
            cj_cuts.setdefault(can_gid, []).append(
                (bm["canonical_pos_px"], cid))
        for em in cov.get("endpoint_migrations", []):
            if em["kind"] == "endpoint_interior":
                cid = _new_cj("endpoint_migration", cov_gid, can_gid,
                              em["covered_pos_px"],
                              em["canonical_pos_px"])
                cj_cuts.setdefault(can_gid, []).append(
                    (em["canonical_pos_px"], cid))
                cj_unions.append(
                    (em["covered_end_global_junction"], cid))
            elif em.get("canonical_vertex"):
                cj_unions.append(
                    (em["covered_end_global_junction"],
                     em["canonical_vertex"]))

    # ---- 拓扑消费门（P0-1/P0-2/P0-3）：逐 CE 判定能否进遍历 ----
    # VJ 已建（含 candidate 降级），此处把 VJ 状态传导到 CE 的
    # 拓扑消费：任一内部附着 VJ 未过证据 → CE 不 union（只降 VJ
    # 不降 CE 会出现"状态 candidate、拓扑已连接"）。ambiguous/
    # conflict 交点与被 canonical 覆盖的弧同理阻断。阻断的 CE
    # 保留候选关系（edge_vertices/overlap 照常输出），未连接端点
    # 与阻断原因入 topology_blocked（主流程并入未接通清单）。
    vj_status_by_id = {v["virtual_junction_id"]: v["status"]
                       for v in virtual_junctions}
    topology_blocked = []
    for ce in continuation_edges:
        if ce["status"] != "probable":
            ce["topology_status"] = ce["status"]
            continue
        cid = ce["continuation_id"]
        va, vb = edge_vertices[cid]
        reasons = []
        blocked_vjs = []
        for side, v in (("a", va), ("b", vb)):
            if v and v.startswith("VJ") \
                    and vj_status_by_id.get(v) != "probable":
                blocked_vjs.append(v)
                reasons.append(
                    "%s 侧内部附着虚拟节点 %s 切线证据未过（candidate）"
                    % (side, v))
            if v in gj_blocked:
                reasons.append(
                    "%s 侧顶点为 %s 全局交点 %s（竞争未裁决）"
                    % (side, gj_status[v], v))
        # P0-A：CE 只在附着位置落入被覆盖区间时才被消费阻断；
        # 附着在独有尾段（区间外）的 CE 正常走拓扑门。无区间
        # 信息的旧映射按整弧覆盖处理（兼容手写映射）。
        cov_sides = []
        for s in ("a", "b"):
            cov_e = covered_arcs.get(ce["global_arc_" + s])
            if cov_e is None:
                continue
            ivs_s = cov_e.get("covered_intervals_on_covered_px")
            pos_s = ce["attachment_%s_global" % s].get(
                "arc_length_pos_px")
            if ivs_s is None or pos_s is None or any(
                    lo - snap <= pos_s <= hi + snap
                    for lo, hi in ivs_s):
                cov_sides.append(s)
        if cov_sides:
            ce["topology_status"] = "canonical_consumed"
            reason = ("弧 %s 被 canonical 消费（%s），接续由消费映射"
                      "承载，不单独 union" % (
                          "、".join(ce["global_arc_" + s]
                                    for s in cov_sides),
                          "、".join(covered_arcs[ce["global_arc_" + s]][
                              "canonical_arc"] for s in cov_sides)))
            ce["topology_block_reason"] = reason
            topology_blocked.append({
                "continuation_id": cid, "kind": "canonical_consumed",
                "reason": reason, "blocked_virtual_junction_ids": [],
                "endpoints": [
                    {"side": s, "global_arc_id": ce["global_arc_" + s],
                     "vertex": edge_vertices[cid][0 if s == "a" else 1],
                     "attachment": ce["attachment_%s_global" % s]}
                    for s in ("a", "b")]})
            continue
        if reasons:
            ce["topology_status"] = "candidate"
            ce["topology_block_reason"] = "；".join(reasons) + \
                "，拓扑消费降级（不 union、不进 seg_adj）"
            ce["blocked_virtual_junction_ids"] = blocked_vjs
            topology_blocked.append({
                "continuation_id": cid, "kind": "evidence_blocked",
                "reason": ce["topology_block_reason"],
                "blocked_virtual_junction_ids": blocked_vjs,
                "endpoints": [
                    {"side": s, "global_arc_id": ce["global_arc_" + s],
                     "vertex": edge_vertices[cid][0 if s == "a" else 1],
                     "attachment": ce["attachment_%s_global" % s]}
                    for s in ("a", "b")]})
        else:
            ce["topology_status"] = "probable"

    # ---- 遍历顶点：probable 接续边两侧顶点并集 ----
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    for gj in global_junctions:
        find(gj["global_junction_id"])
    for vj in virtual_junctions:
        find(vj["virtual_junction_id"])
    for cj in canonical_junctions:
        find(cj["canonical_junction_id"])
    ce_by_cid_topo = {c["continuation_id"]: c
                      for c in continuation_edges}
    for cid, (va, vb) in edge_vertices.items():
        # 只 union 通过拓扑消费门的 CE（P0-1/P0-2/P0-3）
        if ce_by_cid_topo[cid].get("topology_status") != "probable":
            continue
        if va and vb:
            union(va, vb)
    # P0-B 端点迁移：被覆盖交点 union 到 CJ / canonical 端交点，
    # 其余入射弧的子段端随之迁入 canonical 遍历顶点
    for vx, vy in cj_unions:
        if vx and vy:
            union(vx, vy)
    # 切点合并：CJ 切点与既有切点（VJ 或先到 CJ）位置在 snap
    # 内重合时 union 到既有顶点不重复切段；与弧端重合（0.5px
    # 内）的 CJ 切点 union 到端交点——不用 snap 作端部吸附，
    # 否则恰在 snap 处的真实尾段分界会被吞。VJ 切点之间不
    # 合并（保持原行为）。
    cuts_by_arc = {}
    for ga in global_arcs:
        gid = ga["global_arc_id"]
        total_g = polyline_length_px(ga["points_drawing"])
        merged = sorted(vj_lookup.get(gid, []))
        for pos, vid in sorted(cj_cuts.get(gid, [])):
            if pos <= 0.5:
                union(vid, ga["end_a_global_junction"])
                continue
            if pos >= total_g - 0.5:
                union(vid, ga["end_b_global_junction"])
                continue
            hit = next((v for p, v in merged
                        if abs(p - pos) <= snap), None)
            if hit is not None:
                union(vid, hit)
                continue
            merged.append((pos, vid))
            merged.sort()
        cuts_by_arc[gid] = merged
    # 眼圈节点切点（Q9 分段点）：并入 cuts_by_arc。距弧端<=snap
    # 不切；与既有切点 snap 内重合 union 到既有顶点；其余建切点
    # （顶点 id=global_node_id，find 自动登记）。
    node_cut_vertices = []
    for gid in sorted(node_cuts or {}):
        if gid not in ga_by_id:
            continue
        total_g = polyline_length_px(ga_by_id[gid]["points_drawing"])
        merged = cuts_by_arc.get(gid, [])
        for pos, gnid in sorted(node_cuts[gid]):
            if pos <= snap or pos >= total_g - snap:
                # 太近弧端不切：眼圈并入弧端交点并记录（卡扣在
                # 连接处，审查🟡-7），不静默丢
                end_v = (ga_by_id[gid]["end_a_global_junction"]
                         if pos <= snap
                         else ga_by_id[gid]["end_b_global_junction"])
                if end_v:
                    union(gnid, end_v)
                node_cut_vertices.append({
                    "global_node_id": gnid, "global_arc_id": gid,
                    "arc_length_pos_px": round(pos, 1),
                    "cut_vertex": end_v, "merged_with_existing": True,
                    "note": "太近弧端不切，眼圈并入弧端交点（Q9）"})
                continue
            hit = next((v for p, v in merged if abs(p - pos) <= snap), None)
            if hit is not None:
                union(gnid, hit)
                node_cut_vertices.append({
                    "global_node_id": gnid, "global_arc_id": gid,
                    "arc_length_pos_px": round(pos, 1),
                    "cut_vertex": hit, "merged_with_existing": True})
                continue
            merged.append((pos, gnid))
            merged.sort()
            node_cut_vertices.append({
                "global_node_id": gnid, "global_arc_id": gid,
                "arc_length_pos_px": round(pos, 1),
                "cut_vertex": gnid, "merged_with_existing": False})
        cuts_by_arc[gid] = merged
    # 切点 GN 顶点先登记进 union-find，否则 vertex_members 查不到
    # 卡扣切点（审查🟡-5）
    for nc in node_cut_vertices:
        find(nc["global_node_id"])
    vertex_members = {}
    for x in list(parent):
        vertex_members.setdefault(find(x), []).append(x)
    for k in vertex_members:
        vertex_members[k].sort()
    cont_at_vertex = {}
    for ce in continuation_edges:
        if ce.get("topology_status") != "probable":
            continue
        va, vb = edge_vertices[ce["continuation_id"]]
        if va:
            cont_at_vertex.setdefault(find(va), []).append(
                ce["continuation_id"])

    # ---- ArcSegment 切分 ----
    def _trav_vertex(v, seg_id, end):
        """子段端遍历顶点（P0-3）：ambiguous/conflict 交点不作正式
        遍历顶点——每子段端取独立顶点（不经该交点并线），成员
        回指原交点供绘图/定位；其余顶点走 union-find 根。"""
        if not v:
            return None
        if v in gj_blocked:
            tv = "%s#%s#%s" % (v, seg_id, end)
            vertex_members[tv] = [v]
            return tv
        return find(v)

    arc_segments = []
    for ga in global_arcs:
        gid = ga["global_arc_id"]
        rep_pts = ga["points_drawing"]
        total = polyline_length_px(rep_pts)
        cuts = cuts_by_arc.get(gid, [])  # [(pos, vertex)] VJ+CJ
        bounds = [(0.0, ga["end_a_global_junction"])] + \
            [(pos, vid) for pos, vid in cuts] + \
            [(total, ga["end_b_global_junction"])]
        cov = covered_arcs.get(gid)
        dup_ivs = partial_dup.get(gid, [])
        for k in range(len(bounds) - 1):
            (s0, v0), (s1, v1) = bounds[k], bounds[k + 1]
            seg_id = "GS%03d" % (len(arc_segments) + 1)
            seg = {
                "segment_id": seg_id,
                "global_arc_id": gid,
                "rep_observation": ga["rep_observation"],
                "interval_px": [round(s0, 1), round(s1, 1)],
                "length_px": round(s1 - s0, 1),
                "points_drawing": sub_polyline(rep_pts, s0, s1),
                "start_vertex": v0, "end_vertex": v1,
                "start_traversal_vertex": _trav_vertex(v0, seg_id, "start"),
                "end_traversal_vertex": _trav_vertex(v1, seg_id, "end"),
                "status": ga["merge_status"],
            }
            if cov is not None:
                # P0-A 按区间消费：子段中点落在覆盖区间内才
                # canonical_consumed（几何由 canonical 对应区间
                # 承载，区间端点投影到 canonical 折线）；区间外
                # 独有尾段保留遍历与长度，经 CJ 边界顶点接入。
                # 无区间信息的旧映射按整弧消费（兼容手写映射）。
                cov_ivs = cov.get("covered_intervals_on_covered_px")
                mid = (s0 + s1) / 2.0
                in_cov = cov_ivs is None or any(
                    lo - 1e-9 <= mid <= hi + 1e-9
                    for lo, hi in cov_ivs)
                if in_cov:
                    can_pts = ga_by_id[cov["canonical_arc"]][
                        "points_drawing"]
                    pr0 = project_point_to_polyline(
                        point_at_arclength(rep_pts, s0), can_pts)
                    pr1 = project_point_to_polyline(
                        point_at_arclength(rep_pts, s1), can_pts)
                    poss = [p["arc_length_pos_px"]
                            for p in (pr0, pr1) if p]
                    seg["canonical_consumed"] = True
                    seg["canonical_arc"] = cov["canonical_arc"]
                    seg["canonical_interval_px"] = \
                        [round(min(poss), 1), round(max(poss), 1)] \
                        if len(poss) == 2 else None
                else:
                    seg["covered_arc_tail"] = True
                    seg["canonical_arc"] = cov["canonical_arc"]
            if dup_ivs:
                # partial_overlap 低质量侧：与对方重叠的区间长度
                # 记重复量，长度去重口径扣减（不重复累计）
                dup_len = 0.0
                for lo, hi in dup_ivs:
                    dup_len += max(0.0, min(s1, hi) - max(s0, lo))
                seg["overlap_duplicate_length_px"] = round(dup_len, 1)
            arc_segments.append(seg)

    # ---- 子段邻接 ----
    seg_by_id = {s["segment_id"]: s for s in arc_segments}
    incident = {}  # traversal vertex -> [(seg_id, end)]
    for s in arc_segments:
        if s.get("canonical_consumed"):
            continue  # P0-2：被覆盖子段不入射遍历顶点、不计度数
        for tv, end in ((s["start_traversal_vertex"], "start"),
                        (s["end_traversal_vertex"], "end")):
            if tv:
                incident.setdefault(tv, []).append((s["segment_id"], end))
    seg_adj = {s["segment_id"]: [] for s in arc_segments}

    def via_of(tv):
        members = vertex_members.get(tv, [tv])
        if any(m.startswith("GN") for m in members):
            kind = "clip_segment_point"
        elif any(m.startswith("VJ") for m in members):
            kind = "virtual_junction"
        elif any(m.startswith("CJ") for m in members):
            kind = "canonical_junction"
        elif len(members) > 1:
            kind = "continuation"
        else:
            kind = "junction"
        return {"kind": kind, "id": tv, "member_ids": members,
                "continuation_ids": sorted(cont_at_vertex.get(tv, []))}

    def link(sx, sy, via):
        if sx == sy:
            return
        if any(n == sy and v["id"] == via["id"] for n, v in seg_adj[sx]):
            return
        seg_adj[sx].append((sy, via))
        seg_adj[sy].append((sx, via))

    # 同弧相邻子段在 VJ 处确定连续（同一条弧的相邻区间）
    by_arc = {}
    for s in arc_segments:
        if s.get("canonical_consumed"):
            continue  # P0-2：被覆盖子段不建邻接
        by_arc.setdefault(s["global_arc_id"], []).append(s)
    for gid, segs in by_arc.items():
        segs.sort(key=lambda s: s["interval_px"][0])
        for s0, s1 in zip(segs, segs[1:]):
            link(s0["segment_id"], s1["segment_id"],
                 via_of(s0["end_traversal_vertex"]))
    # 恰两子段端入射的遍历顶点：两段相接（端-端接续/度数2交点）
    for tv, ends in incident.items():
        if len(ends) == 2 and ends[0][0] != ends[1][0]:
            link(ends[0][0], ends[1][0], via_of(tv))

    # ---- 接续边几何重叠（重复覆盖核查）----
    for ce in continuation_edges:
        ce["overlap"] = polyline_overlap(
            ga_by_id[ce["global_arc_a"]]["points_drawing"],
            ga_by_id[ce["global_arc_b"]]["points_drawing"])
        va_vb = edge_vertices.get(ce["continuation_id"])
        ce["vertices"] = va_vb
        ce["virtual_junction_id"] = next(
            (v for v in (va_vb or []) if v and v.startswith("VJ")), None)

    vertex_degree = {tv: len(ends) for tv, ends in incident.items()}
    return {"virtual_junctions": virtual_junctions,
            "canonical_junctions": canonical_junctions,
            "arc_segments": arc_segments, "seg_adj": seg_adj,
            "vertex_members": vertex_members,
            "vertex_degree": vertex_degree,
            "edge_vertices": edge_vertices,
            "node_cut_vertices": node_cut_vertices,
            "topology_blocked": topology_blocked}


def _complement_intervals(intervals, total):
    """[0,total] 内覆盖区间之外的未重叠区间列表。"""
    out = []
    cur = 0.0
    for lo, hi in sorted(intervals):
        if lo > cur:
            out.append([round(cur, 1), round(lo, 1)])
        cur = max(cur, hi)
    if cur < total:
        out.append([round(cur, 1), round(total, 1)])
    return out


def _direction_correspondence(pa, pb, tol_px=None):
    """两折线重叠区方向对应：沿 pa 采样顺序看投影到 pb 的弧长
    位置单调性——单调增 "same"，单调减 "reversed"，否则 "mixed"；
    无重叠采样返回 None。"""
    if tol_px is None:
        tol_px = config.STITCH_CURVE_CHAMFER_MAX_PX
    tol_units = tol_px / PPU
    step = config.STITCH_CURVE_SAMPLE_STEP_PX / PPU
    pos = []
    for p in _densify(pa, step):
        pr = project_point_to_polyline(p, pb)
        if pr is not None and pr["dist_units"] <= tol_units:
            pos.append(pr["arc_length_pos_px"])
    if len(pos) < 2:
        return None
    inc = all(b >= a - 1e-9 for a, b in zip(pos, pos[1:]))
    dec = all(b <= a + 1e-9 for a, b in zip(pos, pos[1:]))
    if inc and not dec:
        return "same"
    if dec and not inc:
        return "reversed"
    return "mixed"


def _canonical_quality_key(ga):
    """canonical 选择几何质量键（GPT P1-4 全面复核 P0-2）：来源
    观测多（跨块佐证多）优先，其次代表几何长（完整度高）优先，
    tie-break 取全局弧 id 小者（确定性，不依赖输入顺序）。返回
    可比较元组，越大越优；id 部分取负序号实现"小 id 优先"。"""
    gid = ga["global_arc_id"]
    num = int(gid[2:]) if gid[2:].isdigit() else 0
    return (len(ga["source_observations"]), ga["length_px_geom"], -num)


def build_arc_overlap_relations(global_arcs, continuation_edges,
                                obs_len_by_id):
    """弧间几何重叠关系（GPT 第三轮复核 P0-1）：对每条接续边涉及
    的全局弧对，输出明确关系，不再只旁挂 overlap 证据：
    - duplicate：两侧覆盖比例均 >=STITCH_COVER_FRAC_MIN（同一几何）；
    - covered_by / covers：单侧全覆盖——短弧被长弧完全包含，输出
      covered_arc 与 canonical_arc（规范几何取包含弧代表折线）；
    - partial_overlap：两侧部分重叠，输出双侧重叠区间、方向对应
      与双侧未重叠区间；
    - none：无重叠。
    长度三指标分开（不得混用）：single_path_length_px=规范几何
    （canonical）单条路径长度；geometric_union_length_px=两弧几何
    并集长度（len_a+len_b-重叠长度）；source_observations_
    cumulative_length_px=两侧全部来源观测弧长累计（观测口径，
    含重复观测，只作来源记录）。

    同一弧对在不同弧长位置可有多条接续边（P1-3）：几何重叠只算
    一次，但 relation 保留 continuation_ids 完整列表与每条 CE 的
    两侧附着位置，不只回指第一条。
    duplicate 的 canonical 按几何质量规则选（_canonical_quality_
    key：来源观测数→几何长度→id 小者），不再固定取排序后 pair[0]，
    并输出选择理由。"""
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    # 按弧对分组接续边（保持首次出现顺序，确定性）
    pair_ces = {}
    for ce in continuation_edges:
        pair = tuple(sorted([ce["global_arc_a"], ce["global_arc_b"]]))
        pair_ces.setdefault(pair, []).append(ce)
    relations = []
    for pair, ces in pair_ces.items():
        ga, gb = ga_by_id[pair[0]], ga_by_id[pair[1]]
        # 几何重叠按 pair 朝向（a=pair[0]）只算一次；同时按每条
        # CE 自身 a/b 朝向回填 ce["overlap"]（拓扑阶段复用）
        ov = polyline_overlap(ga["points_drawing"], gb["points_drawing"])
        for ce in ces:
            if ce["global_arc_a"] == pair[0]:
                ce["overlap"] = ov
            else:
                ce["overlap"] = {
                    "overlap_length_px_on_a": ov["overlap_length_px_on_b"],
                    "overlap_span_px_on_a": ov["overlap_span_px_on_b"],
                    "intervals_on_a_px": ov["intervals_on_b_px"],
                    "interval_on_a_px": ov["interval_on_b_px"],
                    "overlap_length_px_on_b": ov["overlap_length_px_on_a"],
                    "overlap_span_px_on_b": ov["overlap_span_px_on_a"],
                    "intervals_on_b_px": ov["intervals_on_a_px"],
                    "interval_on_b_px": ov["interval_on_a_px"],
                    "ambiguous_on_a": ov["ambiguous_on_b"],
                    "ambiguous_on_b": ov["ambiguous_on_a"],
                    "ambiguity_on_a": ov["ambiguity_on_b"],
                    "ambiguity_on_b": ov["ambiguity_on_a"],
                    "tol_px": ov["tol_px"]}
        len_on_a, ivs_a = ov["overlap_length_px_on_a"], \
            ov["intervals_on_a_px"]
        len_on_b, ivs_b = ov["overlap_length_px_on_b"], \
            ov["intervals_on_b_px"]
        la = ga["length_px_geom"]
        lb = gb["length_px_geom"]
        frac_a = len_on_a / la if la else 0.0
        frac_b = len_on_b / lb if lb else 0.0
        thr = config.STITCH_COVER_FRAC_MIN
        canon_reason = None
        if frac_a >= thr and frac_b >= thr:
            rel, covered_arc = "duplicate", None
            canonical = max((ga, gb), key=_canonical_quality_key)[
                "global_arc_id"]
            canon_reason = (
                "duplicate 按几何质量选 canonical：来源观测数 %d vs %d、"
                "几何长度 %.1f vs %.1f px，取 %s（观测多→几何长→id 小者）"
                % (len(ga["source_observations"]),
                   len(gb["source_observations"]), la, lb, canonical))
        elif frac_a >= thr:
            rel, covered_arc, canonical = "covered_by", pair[0], pair[1]
            canon_reason = "covered_by：%s 被 %s 完全包含（覆盖比例 %.3f），" \
                "canonical 取包含弧" % (pair[0], pair[1], frac_a)
        elif frac_b >= thr:
            rel, covered_arc, canonical = "covered_by", pair[1], pair[0]
            canon_reason = "covered_by：%s 被 %s 完全包含（覆盖比例 %.3f），" \
                "canonical 取包含弧" % (pair[1], pair[0], frac_b)
        elif len_on_a > 0 or len_on_b > 0:
            rel, covered_arc, canonical = "partial_overlap", None, None
        else:
            rel, covered_arc, canonical = "none", None, None
        canon_ga = ga_by_id[canonical] if canonical else None
        ovl_len = round((len_on_a + len_on_b) / 2, 1)
        cum_src = sum(obs_len_by_id.get(o, 0.0)
                      for o in ga["source_observations"]
                      + gb["source_observations"])
        relations.append({
            "relation_id": "REL%03d" % (len(relations) + 1),
            "global_arc_a": pair[0], "global_arc_b": pair[1],
            "relation": rel,
            "covered_arc": covered_arc,
            "canonical_arc": canonical,
            "canonical_selection_reason": canon_reason,
            "canonical_geometry": {
                "source_global_arc": canonical,
                "rep_observation": canon_ga["rep_observation"]
                if canon_ga else None,
                "note": "规范几何取 canonical 弧代表折线；被包含弧不"
                        "再单独计长，拓扑/长度按 canonical 消费映射"
                        "（build_canonical_consumption）去重"}
            if canonical else None,
            "continuation_id": ces[0]["continuation_id"],
            "continuation_ids": [c["continuation_id"] for c in ces],
            "continuation_attachments": [
                {"continuation_id": c["continuation_id"],
                 "global_arc_a": c["global_arc_a"],
                 "global_arc_b": c["global_arc_b"],
                 "attachment_a_global": c["attachment_a_global"],
                 "attachment_b_global": c["attachment_b_global"]}
                for c in ces],
            "cover_frac_on_a": round(frac_a, 3),
            "cover_frac_on_b": round(frac_b, 3),
            # 投影序列歧义（P1-4）：任一方向出现跳变/回折/切向
            # 拒绝时覆盖量存疑，关系结论须带此标记供下游降权
            "overlap_ambiguous": bool(ov["ambiguous_on_a"]
                                      or ov["ambiguous_on_b"]),
            "overlap_ambiguity": {"on_a": ov["ambiguity_on_a"],
                                  "on_b": ov["ambiguity_on_b"]},
            "overlap_intervals_on_a_px": ivs_a,
            "overlap_intervals_on_b_px": ivs_b,
            "non_overlap_intervals_on_a_px":
                _complement_intervals(ivs_a, la),
            "non_overlap_intervals_on_b_px":
                _complement_intervals(ivs_b, lb),
            "direction_correspondence": _direction_correspondence(
                ga["points_drawing"], gb["points_drawing"]),
            "lengths_px": {
                "single_path_length_px": canon_ga["length_px_geom"]
                if canon_ga else None,
                "geometric_union_length_px": round(la + lb - ovl_len, 1),
                "source_observations_cumulative_length_px":
                    round(cum_src, 1),
                "arc_a_length_px": la, "arc_b_length_px": lb,
                "overlap_length_px": ovl_len},
        })
    return relations


def build_canonical_consumption(global_arcs, relations,
                                global_junctions=None):
    """canonical 消费映射（GPT P1-4 全面复核 P0-2；GPT 32de1444
    复核 P0-A/P0-B/歧义门）：把弧重叠关系变成拓扑/长度真正消费
    的映射，在拓扑构建之前计算。

    - covered_by / duplicate：按覆盖弧长区间消费（P0-A）——只有
      落在 covered_intervals_on_covered_px 内的子段在拓扑中标记
      canonical_consumed，区间外独有尾段保留遍历与长度；覆盖
      区间边界在被覆盖弧与 canonical 弧两侧各记一个迁移切点
      （boundary_migrations），拓扑阶段建 CanonicalJunction 共享
      顶点，尾段在分界点接入 canonical。
    - 端点入射迁移（P0-B）：被覆盖端交点另有入射弧时，端点投影
      到 canonical 的位置记 endpoint_migrations（内部位置→拓扑
      阶段切段建 CJ 并 union 被覆盖交点；端部位置→union 到
      canonical 端交点）。canonical 与被覆盖弧共用同一端交点
      时连接本就存在，无需迁移。投影超容差（STITCH_CURVE_
      CHAMFER_MAX_PX，与重叠判定同容差）、被覆盖交点或迁移
      目标交点为 ambiguous/conflict 时不可安全迁移 → 整条
      关系降级 blocked，不消费、保留两弧（blocked_relations
      记录原因）。
    - 歧义门：relation.overlap_ambiguous=true（投影跳变/回折/
      切向拒绝）不得自动成为 covered_by/duplicate 消费关系，
      partial_overlap 也不计去重扣减，降 blocked 待裁决。
    - partial_overlap：两弧都保留遍历；几何质量较低一侧的重叠
      区间记为 duplicate 区间，其子段长度按去重口径扣减
      （length_px_deduped），并集长度不重复累计。
    - endpoint_map 仍保留短弧两端全局交点 id、来源观测与投影
      位置（元数据）；真实连接迁移由 migrations 清单在拓扑
      阶段执行，不再只靠 endpoint_map。

    返回 {"covered": {covered_gid: {...映射...}},
          "covered_conflicts": [...],
          "blocked_relations": [{relation_id, reason, ...}],
          "partial_duplicate_intervals": {gid: [[lo,hi],...]},
          "canonical_of": {covered_gid: canonical_gid}}。"""
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    snap = config.STITCH_VJ_END_SNAP_PX
    tol_units = config.STITCH_CURVE_CHAMFER_MAX_PX / PPU
    gj_status = {g["global_junction_id"]: g.get("merge_status")
                 for g in (global_junctions or [])}
    incident = {}
    for g in global_arcs:
        for k in ("end_a_global_junction", "end_b_global_junction"):
            if g.get(k):
                incident.setdefault(g[k], set()).add(g["global_arc_id"])
    covered = {}
    covered_conflicts = []
    blocked_relations = []
    partial_dup_acc = {}
    canonical_of = {}

    def _union_intervals(ivs):
        """区间并集：排序后合并重叠/相邻区间（审查 Y-1）。"""
        if not ivs:
            return []
        out = []
        for lo, hi in sorted((float(a), float(b)) for a, b in ivs):
            if out and lo <= out[-1][1]:
                out[-1][1] = max(out[-1][1], hi)
            else:
                out.append([lo, hi])
        return [[round(a, 1), round(b, 1)] for a, b in out]

    def _endpoint_map(cov_ga, can_ga):
        can_pts = can_ga["points_drawing"]
        total = polyline_length_px(can_pts)
        out = {}
        for end, pt in (("a", cov_ga["points_drawing"][0]),
                        ("b", cov_ga["points_drawing"][-1])):
            pr = project_point_to_polyline(pt, can_pts)
            pos = pr["arc_length_pos_px"] if pr else None
            if pos is None:
                vertex = None
            elif pos <= snap:
                vertex = can_ga["end_a_global_junction"]
            elif pos >= total - snap:
                vertex = can_ga["end_b_global_junction"]
            else:
                vertex = None
            out[end] = {
                "covered_end_global_junction":
                    cov_ga["end_a_global_junction"] if end == "a"
                    else cov_ga["end_b_global_junction"],
                "covered_end_point_drawing": [round(v, 3) for v in pt],
                "canonical_arc_length_pos_px":
                    round(pos, 1) if pos is not None else None,
                "canonical_vertex": vertex,
                "canonical_vertex_kind": "junction" if vertex else
                "interior_position",
                "projection_dist_units":
                    round(pr["dist_units"], 3) if pr else None}
        return out

    def _project_ok(pt, can_pts):
        """投影到 canonical 折线且距离在重叠容差内才算可迁移。"""
        pr = project_point_to_polyline(pt, can_pts)
        if pr is None or pr["dist_units"] > tol_units:
            return None
        return pr

    def _block(rel, status, reason, cov_gid=None, canonical=None):
        rel["canonical_consumption"] = {"status": status,
                                        "reason": reason}
        blocked_relations.append({
            "relation_id": rel["relation_id"],
            "relation": rel["relation"],
            "covered_arc": cov_gid, "canonical_arc": canonical,
            "status": status, "reason": reason})

    for rel in relations:
        pair = (rel["global_arc_a"], rel["global_arc_b"])
        if rel["relation"] in ("covered_by", "duplicate") \
                and rel["canonical_arc"]:
            canonical = rel["canonical_arc"]
            cov_gid = rel["covered_arc"] or (
                pair[1] if canonical == pair[0] else pair[0])
            cov_ga, can_ga = ga_by_id[cov_gid], ga_by_id[canonical]
            side = "a" if cov_gid == pair[0] else "b"
            can_side = "b" if side == "a" else "a"
            # 歧义门（GPT 32de1444 复核新增风险）：投影出现跳变/
            # 回折/切向拒绝时覆盖量存疑，不得自动消费，保留两弧
            if rel.get("overlap_ambiguous"):
                _block(rel, "blocked_ambiguous",
                       "overlap 投影歧义（跳变/回折/切向拒绝）未裁决，"
                       "不自动成为 canonical 消费关系，保留两弧待裁决",
                       cov_gid, canonical)
                continue
            if cov_gid in covered:
                # 审查 Y-1：同一弧被两条 covered_by/duplicate 关系
                # 覆盖时不静默覆盖——保留首条映射，后到关系记入
                # covered_conflicts 并挂到条目上待人工裁决
                covered_conflicts.append({
                    "covered_arc": cov_gid,
                    "kept_relation_id":
                        covered[cov_gid]["relation_id"],
                    "kept_canonical_arc":
                        covered[cov_gid]["canonical_arc"],
                    "extra_relation_id": rel["relation_id"],
                    "extra_canonical_arc": canonical,
                    "note": "同一被覆盖弧出现多条覆盖关系：保留首条"
                            "映射，后到关系只记录不覆盖"})
                covered[cov_gid].setdefault(
                    "also_covered_relation_ids", []).append(
                        rel["relation_id"])
                rel["canonical_consumption"] = {
                    "status": "covered_conflict_kept_first",
                    "reason": "同一被覆盖弧已有首条消费映射，本条只"
                              "记录不覆盖（covered_conflicts）"}
                continue
            ivs_cov = _union_intervals(
                rel["overlap_intervals_on_%s_px" % side])
            total_cov = polyline_length_px(cov_ga["points_drawing"])
            total_can = polyline_length_px(can_ga["points_drawing"])
            can_pts = can_ga["points_drawing"]
            cov_pts = cov_ga["points_drawing"]
            # P0-A 区间边界迁移预验证：覆盖区间内部边界在两侧
            # 各记切点，拓扑阶段建 CJ 共享顶点；投影超容差不可
            # 安全迁移 → 整条关系降级 blocked，不消费
            boundary_migs = []
            unsafe = None
            # 边界取覆盖区间的严格内点端点（不按 snap 排除：恰在
            # snap 处的边界是真实尾段分界，排除会整段吞尾段；只
            # 用 0.5px epsilon 排除区间端点与弧长取整差造成的
            # 伪边界——区间 [0, 755.8] 对弧长 755.84 不是尾段）
            bnd_positions = sorted(
                {p for iv in ivs_cov for p in iv
                 if 0.5 < p < total_cov - 0.5})
            for p in bnd_positions:
                pr = _project_ok(point_at_arclength(cov_pts, p),
                                 can_pts)
                if pr is None:
                    unsafe = ("覆盖区间边界 %.1fpx 投影到 canonical "
                              "超容差 %.2f 单位，不可安全迁移" % (
                                  p, tol_units))
                    break
                boundary_migs.append({
                    "covered_pos_px": round(p, 1),
                    "canonical_pos_px":
                        round(pr["arc_length_pos_px"], 1),
                    "projection_dist_units":
                        round(pr["dist_units"], 3),
                    "kind": "interval_boundary"})
            # P0-B 端点入射迁移预验证：被覆盖端交点另有入射弧
            # 时，端点投影位置记迁移清单；交点竞争未裁决或投影
            # 超容差 → 降级 blocked，不整弧删除
            endpoint_migs = []
            if unsafe is None:
                for end, epos, gjk, pt in (
                        ("a", 0.0, "end_a_global_junction", cov_pts[0]),
                        ("b", total_cov, "end_b_global_junction",
                         cov_pts[-1])):
                    covered_end = any(
                        lo - snap <= epos <= hi + snap
                        for lo, hi in ivs_cov)
                    gj = cov_ga.get(gjk)
                    others = (incident.get(gj, set()) - {cov_gid}) \
                        if gj else set()
                    if not covered_end or not others:
                        continue
                    if canonical in others:
                        # canonical 与被覆盖弧共用同一端交点：其余
                        # 入射弧本就接在 canonical 端点上，连接已
                        # 存在，无需迁移（交点 ambiguous 时各子段
                        # 端仍按 P0-3 独立顶点，不强连）
                        continue
                    if gj_status.get(gj) in ("ambiguous", "conflict"):
                        unsafe = ("被覆盖端交点 %s 为 %s（竞争未裁决），"
                                  "入射关系不可安全迁移" % (
                                      gj, gj_status[gj]))
                        break
                    pr = _project_ok(pt, can_pts)
                    if pr is None:
                        unsafe = ("被覆盖端 %s（交点 %s）投影到 "
                                  "canonical 超容差 %.2f 单位，"
                                  "不可安全迁移" % (end, gj, tol_units))
                        break
                    cpos = pr["arc_length_pos_px"]
                    if cpos <= snap:
                        target = can_ga["end_a_global_junction"]
                        kind = "endpoint_junction"
                    elif cpos >= total_can - snap:
                        target = can_ga["end_b_global_junction"]
                        kind = "endpoint_junction"
                    else:
                        target = None
                        kind = "endpoint_interior"
                    if kind == "endpoint_junction" and \
                            gj_status.get(target) in (
                                "ambiguous", "conflict"):
                        unsafe = ("迁移目标交点 %s 为 %s（竞争未裁决），"
                                  "入射关系不可安全迁移" % (
                                      target, gj_status[target]))
                        break
                    endpoint_migs.append({
                        "covered_end": end,
                        "covered_pos_px": round(epos, 1),
                        "covered_end_global_junction": gj,
                        "other_incident_arcs": sorted(others),
                        "canonical_pos_px": round(cpos, 1),
                        "canonical_vertex": target,
                        "kind": kind,
                        "projection_dist_units":
                            round(pr["dist_units"], 3)})
            if unsafe is not None:
                _block(rel, "blocked_unsafe_migration", unsafe,
                       cov_gid, canonical)
                continue
            covered[cov_gid] = {
                "covered_arc": cov_gid, "canonical_arc": canonical,
                "relation_id": rel["relation_id"],
                "relation": rel["relation"],
                "covered_intervals_on_covered_px": ivs_cov,
                "covered_intervals_on_canonical_px":
                    rel["overlap_intervals_on_%s_px" % can_side],
                "boundary_migrations": boundary_migs,
                "endpoint_migrations": endpoint_migs,
                "endpoint_map": _endpoint_map(cov_ga, can_ga),
                "source_observations": cov_ga["source_observations"],
                "canonical_source_observations":
                    can_ga["source_observations"],
                "note": "按覆盖区间消费（P0-A）：区间内子段不进遍历、"
                        "不计长，几何由 canonical 对应区间承载；区间"
                        "外独有尾段保留遍历，边界经 CJ 共享顶点接入；"
                        "端点入射关系经 endpoint_migrations 在拓扑"
                        "阶段切段迁移（P0-B），endpoint_map 保留端点"
                        "交点/来源元数据"}
            rel["canonical_consumption"] = {
                "status": "consumed",
                "reason": "覆盖区间按区间消费；区间边界 %d 处、端点"
                          "入射迁移 %d 处均已预验证可安全迁移" % (
                              len(boundary_migs), len(endpoint_migs))}
            canonical_of[cov_gid] = canonical
        elif rel["relation"] == "partial_overlap":
            if rel.get("overlap_ambiguous"):
                _block(rel, "blocked_ambiguous",
                       "overlap 投影歧义（跳变/回折/切向拒绝）未裁决，"
                       "重叠量不计入去重扣减，保留两弧待裁决")
                continue
            ga, gb = ga_by_id[pair[0]], ga_by_id[pair[1]]
            lower = min((ga, gb), key=_canonical_quality_key)
            side = "a" if lower["global_arc_id"] == pair[0] else "b"
            # 审查 Y-1：同一弧多次作为低质量侧时区间累积后取
            # 并集，不让后一条关系覆盖前一条的重复区间
            partial_dup_acc.setdefault(
                lower["global_arc_id"], []).extend(
                    rel["overlap_intervals_on_%s_px" % side])
            rel["canonical_consumption"] = {
                "status": "dedup_intervals",
                "reason": "partial_overlap 低质量侧 %s 重叠区间计入"
                          "去重扣减，两弧都保留遍历" %
                          lower["global_arc_id"]}
    partial_dup = {gid: _union_intervals(ivs)
                   for gid, ivs in partial_dup_acc.items()}
    return {"covered": covered,
            "covered_conflicts": covered_conflicts,
            "blocked_relations": blocked_relations,
            "partial_duplicate_intervals": partial_dup,
            "canonical_of": canonical_of}


# ---- R2 全局卡扣区（GPT R55 第二轮复核 P0-2）----

def _bbox_overlap_area(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return ix * iy


def zone_pair_evidence(a, b):
    """两卡扣区观测的候选边证据（召回在外层做，这里算分项）。

    compatible = bbox 重叠达标（IoU>=STITCH_ZONE_IOU_MIN 或较小
    bbox 被包含比例>=STITCH_ZONE_CONTAIN_MIN）+ 尺寸差达标
    （任一侧为贴 tile 边碎片时豁免——碎片尺寸/中心不可与完整
    观测直接比）+ 邻近路径方向一致（两侧都有路径桩切线时，
    任一对切线方向差须 <=STITCH_ZONE_CONT_TANGENT_MAX_DEG，
    P0-2 第 2 条）+ 结构化状态不矛盾（continuation_state 是
    单块处理结果、随裁切变化：blocked=连通性未证，不是反证；
    只有 reconnected 与 uncut 两种阳性机制互斥才判不一致，
    GPT 完整方案复审 P0-5「缺证据≠反证」）。stub_count 差只作
    证据输出、不作硬门（桩数对裁切敏感，硬等值会拆真同物）。"""
    ba, bb = a["bbox_drawing"], b["bbox_drawing"]
    area_a = max(0.0, (ba[2] - ba[0]) * (ba[3] - ba[1]))
    area_b = max(0.0, (bb[2] - bb[0]) * (bb[3] - bb[1]))
    inter = _bbox_overlap_area(ba, bb)
    union = area_a + area_b - inter
    iou = inter / union if union > 0 else 0.0
    contain = inter / min(area_a, area_b) \
        if min(area_a, area_b) > 0 else 0.0
    frag = a["is_fragment"] or b["is_fragment"]
    w_diff = abs(a["w_px"] - b["w_px"])
    h_diff = abs(a["h_px"] - b["h_px"])
    size_ok = frag or (w_diff <= config.STITCH_ZONE_SIZE_DIFF_MAX_PX
                       and h_diff <= config.STITCH_ZONE_SIZE_DIFF_MAX_PX)
    sa, sb = a["status_structured"], b["status_structured"]
    # blocked=连通性未证（随裁切变化），不是身份反证；只有两种
    # 阳性机制 reconnected/uncut 互斥才判状态不一致
    state_ok = not {sa["continuation_state"],
                    sb["continuation_state"]} == {"reconnected", "uncut"}
    # 邻近路径方向：两侧都有路径桩切线时，任一对方向差须达标
    tang_angles = [angle_deg(ta, tb)
                   for ta in a.get("stub_tangents_drawing", [])
                   for tb in b.get("stub_tangents_drawing", [])]
    tang_angles = [x for x in tang_angles if x is not None]
    tang_min = min(tang_angles) if tang_angles else None
    tang_ok = tang_min is None or \
        tang_min <= config.STITCH_ZONE_CONT_TANGENT_MAX_DEG
    overlap_ok = (iou >= config.STITCH_ZONE_IOU_MIN
                  or contain >= config.STITCH_ZONE_CONTAIN_MIN)
    fail = []
    if not overlap_ok:
        fail.append("bbox 重叠不足（IoU %.3f<%.2f 且包含比例 %.3f<%.2f）"
                    % (iou, config.STITCH_ZONE_IOU_MIN, contain,
                       config.STITCH_ZONE_CONTAIN_MIN))
    if not size_ok:
        fail.append("尺寸差超限（w 差 %dpx/h 差 %dpx > %dpx）"
                    % (w_diff, h_diff, config.STITCH_ZONE_SIZE_DIFF_MAX_PX))
    if not tang_ok:
        fail.append("邻近路径方向不一致（路径桩切线最小方向差 %.1f°>"
                    "%.0f°）" % (tang_min,
                                 config.STITCH_ZONE_CONT_TANGENT_MAX_DEG))
    if not state_ok:
        fail.append("结构化状态不一致（%s vs %s，阳性机制互斥）"
                    % (sa["continuation_state"], sb["continuation_state"]))
    return {
        "center_dist_units": round(dist(a["drawing"], b["drawing"]), 3),
        "bbox_iou": round(iou, 3),
        "bbox_contain_frac_smaller": round(contain, 3),
        "w_diff_px": w_diff, "h_diff_px": h_diff,
        "either_fragment": frag,
        "stub_tangent_min_angle_deg":
            round(tang_min, 2) if tang_min is not None else None,
        "state_a": sa["continuation_state"],
        "state_b": sb["continuation_state"],
        "stub_count_a": sa["stub_count"], "stub_count_b": sb["stub_count"],
        "stub_count_diff": abs(sa["stub_count"] - sb["stub_count"]),
        "overlap_ok": overlap_ok, "size_ok": size_ok, "state_ok": state_ok,
        "tangent_ok": tang_ok,
        "compatible": not fail, "fail_reasons": fail,
    }


def classify_zone_type(members):
    """全局区类型候选（P0-2 第 5 条）：任一成员观测有眼圈节点
    候选、或有路径桩、或已接续/未切断 → clip_zone（真实卡扣区）；
    全无 → non_path_region_suspected（连接器详图等非路径区误报，
    标排除/待确认）。不凭骨架复杂度建节点：判据只用上游已登记
    的节点/桩/接续证据。"""
    has_node = any(m["has_eyelet_node"] for m in members)
    has_stub = any(m["status_structured"]["stub_count"] > 0
                   for m in members)
    has_conn = any(m["status_structured"]["continuation_state"]
                   in ("reconnected", "uncut") for m in members)
    ev = {"any_eyelet_node": has_node, "any_path_stub": has_stub,
          "any_reconnected_or_uncut": has_conn}
    if has_node or has_stub or has_conn:
        return "clip_zone", ev
    return "non_path_region_suspected", ev


def build_global_zones(zone_obs, node_obs, node_to_global):
    """跨块卡扣区对应成组（P0-2 第 1/2 条）：中心距离/bbox 重叠
    召回 → zone_pair_evidence 判 compatible（候选/兼容边分开）→
    constrained_groups 完全连接成组（同 tile 互斥在候选层已排除，
    组内同 tile 多观测由 group_status 判 conflict）；每组一个
    global_zone（几何范围取最大成员 bbox 为代表、中心、类型
    候选、来源观测与原始结构化证据、关联眼圈全局节点）。无真值
    验收前 confirmed 恒 0（group_status 口径同节点/弧）。"""
    edges = []
    compat = {}
    for i, j in _recall_zone_pairs(zone_obs):
            ev = zone_pair_evidence(zone_obs[i], zone_obs[j])
            compat[(i, j)] = ev["compatible"]
            edges.append({
                "a": zone_obs[i]["observation_id"],
                "b": zone_obs[j]["observation_id"],
                "evidence": ev, "compatible": ev["compatible"],
                "status": "candidate_match" if ev["compatible"]
                          else "rejected",
            })
    groups, conflicts = constrained_groups(
        zone_obs, lambda i, j: compat.get((min(i, j), max(i, j)), False))
    competing = set()
    for i, j in conflicts:
        competing.add(i); competing.add(j)
    # 眼圈节点观测 → 全局节点（按 tile+zone_id 关联到区观测）
    node_gn_by_zone = {}
    for n in node_obs:
        gn = node_to_global.get(n["observation_id"])
        if gn:
            node_gn_by_zone.setdefault((n["tile"], n["zone_id"]),
                                       []).append(gn)
    global_zones = []
    zone_to_global = {}
    for gi, g in enumerate(groups):
        st, why = group_status(g, zone_obs, conflicts, competing)
        gid = "GZ%03d" % (gi + 1)
        members = [zone_obs[i] for i in g]
        rep = max(members, key=lambda m: m["w_px"] * m["h_px"])
        ztype, type_ev = classify_zone_type(members)
        assoc_nodes = sorted({gn for m in members
                              for gn in node_gn_by_zone.get(
                                  (m["tile"], m["local_id"]), [])})
        for m in members:
            zone_to_global[m["observation_id"]] = gid
        global_zones.append({
            "global_zone_id": gid, "kind": "clip_zone",
            "source_observations": [m["observation_id"] for m in members],
            "source_tiles": sorted({m["tile"] for m in members}),
            "merge_status": st, "status_reason": why,
            "rep_observation": rep["observation_id"],
            "bbox_drawing": rep["bbox_drawing"],
            "center_drawing": rep["drawing"],
            "type_candidate": ztype, "type_evidence": type_ev,
            "associated_global_nodes": assoc_nodes,
            "members": [{
                "observation_id": m["observation_id"], "tile": m["tile"],
                "local_id": m["local_id"],
                "bbox_drawing": m["bbox_drawing"],
                "is_fragment": m["is_fragment"],
                "has_eyelet_node": m["has_eyelet_node"],
                "status_structured": m["status_structured"],
            } for m in members],
        })
    return global_zones, edges, zone_to_global


def _point_bbox_dist(p, bbox):
    dx = max(bbox[0] - p[0], 0.0, p[0] - bbox[2])
    dy = max(bbox[1] - p[1], 0.0, p[1] - bbox[3])
    return math.hypot(dx, dy)


def zone_arc_relation(bbox, pts):
    """区-弧几何关系五分类（P0-2 第 3 条，+整弧在区内）：按全局弧
    代表折线点相对区 bbox 的位置判定。enters/leaves 以折线存储
    点序为参照（enters=点序上由区外进入并终止于区内；leaves=
    起于区内并离开；点序方向本身无物理流向含义，方向证据由
    经区接续的端切线另行给出）：
    - passes_through：区内点两侧（点序前后）都有区外点；
    - enters：仅点序前有区外点（弧终止于区内）；
    - leaves：仅点序后有区外点（弧起于区内）；
    - inside_zone：整弧点都在区内（五分类外的显式子情形）；
    - near_only：无区内点但折线到 bbox 最小距离 <=
      STITCH_ZONE_NEAR_TOL_UNITS（仅靠近，不连接）；
    - none：其余（无路径关联）。
    折线先按 0.5 单位加密再判定（稀疏折线段可能穿区而端点在
    区外、或贴区而过但顶点远；生产骨架点本已 1px 密，加密
    无实质变化）。"""
    pts = _densify(pts, 0.5)
    x1, y1, x2, y2 = bbox
    inside = [i for i, p in enumerate(pts)
              if x1 <= p[0] <= x2 and y1 <= p[1] <= y2]
    if not inside:
        dmin = min(_point_bbox_dist(p, bbox) for p in pts)
        rel = "near_only" if dmin <= config.STITCH_ZONE_NEAR_TOL_UNITS \
            else "none"
        return rel, {"n_inside_points": 0,
                     "min_dist_units": round(dmin, 3)}
    first, last = inside[0], inside[-1]
    ext_before = first > 0
    ext_after = last < len(pts) - 1
    if ext_before and ext_after:
        rel = "passes_through"
    elif ext_before:
        rel = "enters"
    elif ext_after:
        rel = "leaves"
    else:
        rel = "inside_zone"
    return rel, {"n_inside_points": len(inside),
                 "first_inside_point": [round(v, 3) for v in pts[first]],
                 "last_inside_point": [round(v, 3) for v in pts[last]],
                 "min_dist_units": 0.0}


def build_zone_arc_relations(global_zones, global_arcs):
    """全部全局区×全局弧关系（只列非 none，none 只计数）。"""
    relations = []
    counts = {"passes_through": 0, "enters": 0, "leaves": 0,
              "inside_zone": 0, "near_only": 0, "none": 0}
    for gz in global_zones:
        for ga in global_arcs:
            rel, ev = zone_arc_relation(gz["bbox_drawing"],
                                        ga["points_drawing"])
            counts[rel] += 1
            if rel != "none":
                relations.append({
                    "global_zone_id": gz["global_zone_id"],
                    "global_arc_id": ga["global_arc_id"],
                    "relation": rel, "evidence": ev})
    return relations, counts


def build_zone_continuations(global_zones, global_arcs, relations,
                             rep_obs_by_ga):
    """经区候选接续（P0-2 第 4 条）：真实卡扣遮挡路径时，两条
    全局弧各一端终止于同一 clip_zone 全局区、位于区中心对侧、
    端切线方向对齐 → 「入口弧—卡扣节点—出口弧」候选接续
    （卡扣节点=区关联眼圈全局节点，无则记 None）。与 BX 接续
    同状态体系：唯一候选对且切线达标 → probable，多候选竞争
    → candidate，confirmed 恒 0。区内几何未被观测（区内骨架
    已挖除），本轮只登记关系与证据、不进遍历（enters_traversal
    =False），不冒充已接通路径。non_path_region_suspected 区
    不建接续（第 5 条）。"""
    rel_by_zone = {}
    for r in relations:
        rel_by_zone.setdefault(r["global_zone_id"], []).append(r)
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    out = []
    for gz in global_zones:
        if gz["type_candidate"] != "clip_zone":
            continue
        bbox = gz["bbox_drawing"]
        ctr = gz["center_drawing"]
        # 终止于区内的弧端：relation enters/leaves 且恰一端在区内
        ends = []
        for r in rel_by_zone.get(gz["global_zone_id"], []):
            if r["relation"] not in ("enters", "leaves"):
                continue
            ga = ga_by_id[r["global_arc_id"]]
            pts = ga["points_drawing"]
            rep = rep_obs_by_ga.get(ga["global_arc_id"], {})
            for end_name, p, tang_px in (
                    ("a", pts[0], rep.get("tangent_a_px")),
                    ("b", pts[-1], rep.get("tangent_b_px"))):
                if bbox[0] <= p[0] <= bbox[2] and \
                        bbox[1] <= p[1] <= bbox[3]:
                    # px 切线（y 向下）→ 整图切线（y 向上）
                    tang = [tang_px[0], -tang_px[1]] if tang_px else None
                    ends.append({"global_arc_id": ga["global_arc_id"],
                                 "end": end_name, "point": p,
                                 "tangent_drawing": tang})
        pairs = []
        for i in range(len(ends)):
            for j in range(i + 1, len(ends)):
                ea, eb = ends[i], ends[j]
                if ea["global_arc_id"] == eb["global_arc_id"]:
                    continue
                va = [ea["point"][0] - ctr[0], ea["point"][1] - ctr[1]]
                vb = [eb["point"][0] - ctr[0], eb["point"][1] - ctr[1]]
                opposite = (va[0] * vb[0] + va[1] * vb[1]) < 0
                tang = angle_deg(ea["tangent_drawing"],
                                 eb["tangent_drawing"]) \
                    if ea["tangent_drawing"] and eb["tangent_drawing"] \
                    else None
                tang_ok = tang is not None and \
                    tang <= config.STITCH_ZONE_CONT_TANGENT_MAX_DEG
                if opposite and tang_ok:
                    pairs.append((ea, eb, tang))
        for ea, eb, tang in pairs:
            status = "probable" if len(pairs) == 1 else "candidate"
            out.append({
                "zone_continuation_id": "ZC%03d" % (len(out) + 1),
                "global_zone_id": gz["global_zone_id"],
                "clip_node_global_ids": gz["associated_global_nodes"],
                "arc_a": ea["global_arc_id"], "end_a": ea["end"],
                "arc_b": eb["global_arc_id"], "end_b": eb["end"],
                "evidence": {
                    "end_a_point": [round(v, 3) for v in ea["point"]],
                    "end_b_point": [round(v, 3) for v in eb["point"]],
                    "opposite_sides_of_center": True,
                    "tangent_angle_deg": round(tang, 2),
                    "tangent_max_deg":
                        config.STITCH_ZONE_CONT_TANGENT_MAX_DEG,
                    "n_candidate_pairs_in_zone": len(pairs)},
                "status": status,
                "status_reason": "唯一候选对且端切线对齐（区内几何未"
                                 "观测，未真值验收，不确认）"
                                 if status == "probable" else
                                 "同区多候选对竞争，不强选",
                "enters_traversal": False,
                "enters_traversal_reason": "区内几何未观测，本轮只登记"
                                           "候选关系，不进遍历",
            })
    return out


def build_path_sequences(arc_segments, seg_adj, vertex_members,
                         gj_by_id, vj_by_id, continuation_edges,
                         cj_by_id=None):
    """路径序列：segment 邻接图上的极大链（不算主干 R57）。子段间
    连接：同弧相邻子段经虚拟节点确定连续；恰两子段端入射的
    遍历顶点（度数 2 交点/端-端接续并顶点）相接；candidate
    接续边不进遍历（未确认不强连）。序列状态继承组成弧/交点/
    虚拟节点/接续边状态（P1-4）：任一关键连接未确认，序列不得
    标 confirmed（本轮 confirmed 恒 0）。被 canonical 覆盖的
    子段不进序列（几何由 canonical 区间承载）。

    自 main 抽出为独立函数（GPT 32de1444 复核 P0-A/P0-B 测试
    需要对合成拓扑直接断言 path sequence 连通性），行为与抽出
    前一致（抽出后重跑 md5 不变验证）。"""
    seg_by_id = {s["segment_id"]: s for s in arc_segments}
    ce_by_id = {c["continuation_id"]: c for c in continuation_edges}

    def _seq_status(seq_segs, conns):
        rank = {"confirmed_match": 3, "probable_match": 2,
                "confirmed": 3, "probable": 2}
        vals = [rank.get(seg_by_id[s]["status"], 1) for s in seq_segs]
        vids = set()
        for s in seq_segs:
            for k in ("start_vertex", "end_vertex"):
                if seg_by_id[s][k]:
                    vids.add(seg_by_id[s][k])
        for v in vids:
            if v in gj_by_id:
                vals.append(rank.get(gj_by_id[v]["merge_status"], 1))
            elif v in vj_by_id:
                vals.append(rank.get(vj_by_id[v]["status"], 1))
            elif cj_by_id and v in cj_by_id:
                vals.append(rank.get(cj_by_id[v]["status"], 1))
        cids = set()
        for c in conns:
            cids.update(c.get("continuation_ids", []))
        vals += [rank.get(ce_by_id[c]["status"], 1) for c in cids]
        m = min(vals) if vals else 1
        return {3: "confirmed", 2: "probable", 1: "candidate"}[m], vids, cids

    def _outer_vertex(seg_id, via):
        """序列端子段的外侧遍历顶点：经连接顶点进入时取另一端；
        无连接（单段序列）取起点端。"""
        s = seg_by_id[seg_id]
        if via is None:
            return s["start_traversal_vertex"]
        return s["end_traversal_vertex"] \
            if s["start_traversal_vertex"] == via["id"] \
            else s["start_traversal_vertex"]

    used_segs = set()
    used_links = set()
    sequences = []

    def _walk(start, first_nb, first_via):
        seq = [start]
        conns = []
        used_segs.add(start)
        prev, cur, via = start, first_nb, first_via
        while True:
            key = tuple(sorted([prev, cur])) + (via["id"],)
            if key in used_links or cur in used_segs:
                break
            used_links.add(key)
            seq.append(cur)
            conns.append({"between": [prev, cur], **via})
            used_segs.add(cur)
            nxts = [(n, v) for n, v in seg_adj[cur] if n != prev
                    and tuple(sorted([cur, n])) + (v["id"],)
                    not in used_links]
            if len(seg_adj[cur]) != 2 or len(nxts) != 1:
                break
            prev, cur, via = cur, nxts[0][0], nxts[0][1]
        return seq, conns

    def _emit(seq, conns, note=None):
        st, vids, cids = _seq_status(seq, conns)
        arc_ids = []
        for s in seq:
            gid = seg_by_id[s]["global_arc_id"]
            if not arc_ids or arc_ids[-1] != gid:
                arc_ids.append(gid)
        chain = [{"type": "segment", "id": s,
                  "global_arc_id": seg_by_id[s]["global_arc_id"],
                  "interval_px": seg_by_id[s]["interval_px"],
                  "status": seg_by_id[s]["status"]} for s in seq]
        chain += [{"type": "junction", "id": v,
                   "status": gj_by_id[v]["merge_status"]}
                  for v in sorted(vids) if v in gj_by_id]
        chain += [{"type": "virtual_junction", "id": v,
                   "status": vj_by_id[v]["status"]}
                  for v in sorted(vids) if v in vj_by_id]
        chain += [{"type": "canonical_junction", "id": v,
                   "status": cj_by_id[v]["status"]}
                  for v in sorted(vids) if cj_by_id and v in cj_by_id]
        chain += [{"type": "continuation", "id": c,
                   "status": ce_by_id[c]["status"]} for c in sorted(cids)]
        fv = _outer_vertex(seq[0], conns[0] if conns else None)
        tvv = _outer_vertex(seq[-1], conns[-1] if conns else None)
        if not conns:  # 单段序列：from=起点端、to=终点端
            fv = seg_by_id[seq[0]]["start_traversal_vertex"]
            tvv = seg_by_id[seq[0]]["end_traversal_vertex"]
        rec = {"sequence_id": "SEQ%03d" % (len(sequences) + 1),
               "segment_ids": seq, "global_arc_ids": arc_ids,
               "connections": conns,
               "from_vertex": {"vertex": fv,
                               "member_ids": vertex_members.get(fv, [fv])},
               "to_vertex": {"vertex": tvv,
                             "member_ids": vertex_members.get(tvv, [tvv])},
               "n_segments": len(seq), "n_arcs": len(arc_ids),
               "length_px": round(sum(seg_by_id[s]["length_px"]
                                      for s in seq), 1),
               # 去重口径长度（P0-2）：扣 partial_overlap 低质量侧
               # 重叠重复量；被 canonical 覆盖子段不入序列不计长
               "length_px_deduped": round(sum(
                   seg_by_id[s]["length_px"]
                   - seg_by_id[s].get("overlap_duplicate_length_px", 0.0)
                   for s in seq), 1),
               "sequence_status": st,
               "evidence_chain": chain}
        if note:
            rec["note"] = note
        sequences.append(rec)

    # P0-2：被 canonical 覆盖的子段不进路径序列（几何由 canonical
    # 区间承载，端点信息在消费映射保留）
    walkable = [s for s in arc_segments if not s.get("canonical_consumed")]
    starts = [s["segment_id"] for s in walkable
              if len(seg_adj[s["segment_id"]]) != 2]
    for s in starts:
        if s in used_segs:
            continue
        if not seg_adj[s]:
            used_segs.add(s)
            _emit([s], [], note="环或孤立子段")
            continue
        for nb, via in seg_adj[s]:
            if tuple(sorted([s, nb])) + (via["id"],) in used_links:
                continue
            seq, conns = _walk(s, nb, via)
            _emit(seq, conns)
    for s in walkable:  # 纯环（邻接度全 2 的剩余连通分量）
        sid = s["segment_id"]
        if sid in used_segs:
            continue
        nb, via = seg_adj[sid][0]
        seq, conns = _walk(sid, nb, via)
        _emit(seq, conns, note="环")
    return sequences


def _recall_point_pairs(items, tol):
    """点候选召回（跨 tile 互斥+距离<=tol）：空间索引或全对 oracle，
    由 config.STITCH_USE_SPATIAL_INDEX 切换；返回排序 (i,j) 列表，
    与旧嵌套循环枚举顺序一致，后续判据不变（P0-2）。"""
    pts = [tuple(it["drawing"]) for it in items]
    tiles = [it["tile"] for it in items]
    if config.STITCH_USE_SPATIAL_INDEX:
        return spatial_index.point_candidate_pairs(pts, tol, tiles)
    return spatial_index.brute_point_candidate_pairs(pts, tol, tiles)


def _recall_bbox_pairs(items, tol):
    """bbox 候选召回（跨 tile 互斥+bbox 间隙<=tol）：同上。"""
    bbs = [list(it["bbox_drawing"]) for it in items]
    tiles = [it["tile"] for it in items]
    if config.STITCH_USE_SPATIAL_INDEX:
        return spatial_index.bbox_candidate_pairs(bbs, tol, tiles)
    return spatial_index.brute_bbox_candidate_pairs(bbs, tol, tiles)


def _recall_zone_pairs(items):
    """卡扣区召回：中心距离<=STITCH_ZONE_RECALL_TOL_UNITS 或 bbox
    重叠>0（与旧判据逐字等价：旧代码排除条件为两者同时不成立）。"""
    tol = config.STITCH_ZONE_RECALL_TOL_UNITS
    by_point = set(_recall_point_pairs(items, tol))
    by_bbox = set(_recall_bbox_pairs(items, 0.0))
    # bbox 间隙<=0 含贴边（重叠面积=0）；旧判据要求重叠面积>0，
    # 贴边对再过面积判据过滤，保持集合等价。
    out = set(by_point)
    for i, j in by_bbox:
        if _bbox_overlap_area(items[i]["bbox_drawing"],
                              items[j]["bbox_drawing"]) > 0:
            out.add((i, j))
    return sorted(out)


def main(tiles=None, manifest_path=None, out_dir=None):
    """拼接入口（P1-05）：先 preflight 门禁，通过才进拼接。

    tiles=[(tile_id, rel_json), ...]，缺省用静态 TILES（逐项
    强制校验，无旁路）；manifest_path 缺省
    config.STITCH_ELIGIBILITY_MANIFEST_REL；out_dir 缺省模块
    OUT。门禁失败抛 PreflightError，此时未读拼接数据、未建
    输出目录、未写任何输出。"""
    requested = list(tiles) if tiles is not None else list(TILES)
    verified = preflight_tiles(requested,
                               manifest_path=manifest_path)
    # registry 记 manifest 哈希（Gimi 补审）：产物可回指门禁清单
    _mp = Path(manifest_path) if manifest_path else \
        ROOT / config.STITCH_ELIGIBILITY_MANIFEST_REL
    _msha = hashlib.sha256(_mp.read_bytes()).hexdigest()
    global OUT
    _out_old = OUT
    if out_dir is not None:
        OUT = Path(out_dir)
    try:
        _stitch_main(verified, manifest_sha=_msha,
                     manifest_path=str(_mp))
    finally:
        OUT = _out_old


def _stitch_main(verified, manifest_sha=None, manifest_path=None):
    # verified=[(tile_id, rel_json, 已验证记录)]（preflight
    # 返回）；load_tile 按记录哈希重验（P2-02 竞态保护）。
    # 形状校验（自家审查 🟡-4）：畸形 verified 直接拒，
    # 不许直调传伪造记录绕过 preflight。
    for _v in verified:
        if not (isinstance(_v, (list, tuple)) and len(_v) == 3
                and isinstance(_v[2], dict)
                and isinstance(_v[2].get("json_sha256"), str)
                and isinstance(_v[2].get("skeleton_sha256"), str)):
            raise PreflightError(
                f"_stitch_main verified 形状畸形（须 preflight "
                f"返回的三元组）: {_v!r}")
    # 输出目录时序（GPT 第六轮 §1.3）：全部 tile 加载+哈希
    # 验证成功后才建输出目录，load 阶段竞态失败不留空目录。
    tiles = [load_tile(tid, rel, expected=rec)
             for tid, rel, rec in verified]
    OUT.mkdir(parents=True, exist_ok=True)
    registry = {"generated_by": "stitch_pilot.py (R55 原型)",
                "eligibility_manifest": manifest_path,
                "eligibility_manifest_sha256": manifest_sha,
                "tiles": [], "observations": []}
    all_obs = {"arcs": [], "junctions": [], "nodes": [], "zones": [], "bx": []}
    for t in tiles:
        registry["tiles"].append({
            "tile": t["tile"], "run_id": t["run_id"],
            "bbox_drawing": t["bbox"], "json_path": t["json_path"],
            "json_sha256": t["json_sha256"],
            "skeleton_path": t["skel_path"], "skeleton_sha256": t["skel_sha256"],
            "code_version": t["json"].get("code_version"),
        })
        o = build_observations(t)
        for k in all_obs:
            all_obs[k].extend(o[k])
            registry["observations"].extend(
                {kk: vv for kk, vv in x.items()
                 if kk not in ("points_drawing", "points_px")}
                for x in o[k])

    # ---- 节点（眼圈）候选边与成组 ----
    # 召回=中心距离 <=STITCH_NODE_RECALL_TOL_UNITS；compatible 须
    # 距离+半径差+coverage 差三项全过（node_pair_evidence，P1-1）。
    nodes = all_obs["nodes"]
    node_edges = []
    compat_n = {}
    for i, j in _recall_point_pairs(
            nodes, config.STITCH_NODE_RECALL_TOL_UNITS):
            ev = node_pair_evidence(nodes[i], nodes[j])
            compat_n[(i, j)] = ev["compatible"]
            node_edges.append({
                "a": nodes[i]["observation_id"], "b": nodes[j]["observation_id"],
                "evidence": ev, "compatible": ev["compatible"],
                "status": "candidate_match" if ev["compatible"] else "rejected",
            })
    ngroups, nconf = constrained_groups(
        nodes, lambda i, j: compat_n.get((min(i, j), max(i, j)), False))
    ncompeting = set()
    for i, j in nconf:
        ncompeting.add(i); ncompeting.add(j)
    global_nodes = []
    for gi, g in enumerate(ngroups):
        st, why = group_status(g, nodes, nconf, ncompeting)
        global_nodes.append({
            "global_node_id": "GN%03d" % (gi + 1), "kind": "eyelet_node",
            "source_observations": [nodes[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "drawing": nodes[g[0]]["drawing"],
        })

    # ---- 交点（弧端点）成组 ----
    # compatible=距离+度数一致性（junction_pair_evidence，Y-2）；
    # 候选边逐条输出证据（被 degree 拒的也留痕）。
    juncs = all_obs["junctions"]
    compat_j = {}
    junction_edges = []
    for i, j in _recall_point_pairs(
            juncs, config.STITCH_JUNCTION_TOL_UNITS):
                ev = junction_pair_evidence(juncs[i], juncs[j])
                compat_j[(i, j)] = ev["compatible"]
                junction_edges.append({
                    "a": juncs[i]["observation_id"],
                    "b": juncs[j]["observation_id"],
                    "evidence": ev,
                    "status": "candidate_match" if ev["compatible"]
                              else "rejected",
                })
    jgroups, jconf = constrained_groups(
        juncs, lambda i, j: compat_j.get((min(i, j), max(i, j)), False))
    jcompeting = set()
    for i, j in jconf:
        jcompeting.add(i); jcompeting.add(j)
    global_junctions = []
    junc_to_global = {}
    for gi, g in enumerate(jgroups):
        st, why = group_status(g, juncs, jconf, jcompeting)
        gid = "GJ%03d" % (gi + 1)
        for i in g:
            junc_to_global[juncs[i]["observation_id"]] = gid
        global_junctions.append({
            "global_junction_id": gid,
            "source_observations": [juncs[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "drawing": juncs[g[0]]["drawing"],
            "degrees": [juncs[i]["degree"] for i in g],
        })

    # ---- 弧候选边与成组 ----
    arcs = [a for a in all_obs["arcs"]
            if a["length_px"] >= config.STITCH_MIN_ARC_LEN_PX]
    short_arcs = [a for a in all_obs["arcs"]
                  if a["length_px"] < config.STITCH_MIN_ARC_LEN_PX]
    arc_edges = []
    compat_a = {}
    tol = config.STITCH_ARC_RECALL_TOL_UNITS
    for i, j in _recall_bbox_pairs(arcs, tol):
            ev = arc_pair_evidence(arcs[i], arcs[j])
            if ev["endpoint_dist_sum_units"] > 2 * tol and not ev["compatible"]:
                continue
            compat_a[(i, j)] = ev["compatible"]
            arc_edges.append({
                "a": arcs[i]["observation_id"], "b": arcs[j]["observation_id"],
                "evidence": ev,
                "status": "candidate_match" if ev["compatible"] else "rejected",
            })
    agroups, aconf = constrained_groups(
        arcs, lambda i, j: compat_a.get((min(i, j), max(i, j)), False))
    acompeting = set()
    for i, j in aconf:
        acompeting.add(i); acompeting.add(j)
    global_arcs = []
    arc_to_global = {}
    for gi, g in enumerate(agroups):
        st, why = group_status(g, arcs, aconf, acompeting)
        gid = "GA%03d" % (gi + 1)
        rep = arcs[g[0]]
        for i in g:
            arc_to_global[arcs[i]["observation_id"]] = gid
        global_arcs.append({
            "global_arc_id": gid,
            "source_observations": [arcs[i]["observation_id"] for i in g],
            "merge_status": st, "status_reason": why,
            "rep_observation": rep["observation_id"],
            "points_drawing": rep["points_drawing"],
            # 几何长度：代表折线弧长，与 arc_segments/path_sequences
            # 的 length_px 同口径（审查 Y-2）；骨架像素计数对斜线/
            # 曲线系统性偏短，只作观测记录，不得当长度用。
            "length_px_geom": round(
                polyline_length_px(rep["points_drawing"]), 1),
            "length_px_rep_skel_count": rep["length_px"],
            "end_a_global_junction": junc_to_global.get(rep["end_a_junction"]),
            "end_b_global_junction": junc_to_global.get(rep["end_b_junction"]),
        })

    # ---- 全局卡扣区（R2，GPT R55 第二轮复核 P0-2）----
    node_to_global = {}
    for gn in global_nodes:
        for oid in gn["source_observations"]:
            node_to_global[oid] = gn["global_node_id"]
    global_zones, zone_edges, zone_to_global = build_global_zones(
        all_obs["zones"], nodes, node_to_global)

    # ---- 边界穿越点接续（GPT R55 第二轮复核 P0-1）----
    # BX 先关联本 tile 弧端点，再找对侧（重合 BX 或穿过该点的弧），
    # 双方都有有效全局弧才建 continuation edge；接续边进全局邻接
    # 影响路径遍历。重复弧归并与相邻段接续分开两种关系。
    bxs = all_obs["bx"]
    bx_assoc = associate_bx(bxs, all_obs["arcs"])
    tile_bboxes = {t["tile"]: t["bbox"] for t in tiles}
    global_arc_points = {g["global_arc_id"]: g["points_drawing"]
                         for g in global_arcs}
    continuation_edges, bx_records, cont_conflict_groups = \
        bx_continuation_candidates(
            bxs, all_obs["arcs"], bx_assoc, arc_to_global, tile_bboxes,
            global_arc_points)
    bx_edges = bx_records  # 兼容旧输出键名：BX 配对审计记录

    # ---- 全局图：segment 级拓扑、路径序列、终端、未接通 ----
    # 度数口径（GPT a0cf9ff 复核 P1-3）：local_junction_degree 只数
    # 弧端交点邻接（加入 BX 接续前）；global_topology_degree 在
    # segment 图（子段+虚拟节点+接续并顶点）建完后统一计算，
    # terminals 按最终图度数 1 统计。
    adj = {}
    for ga in global_arcs:
        for end in ("end_a_global_junction", "end_b_global_junction"):
            gj = ga[end]
            if gj:
                adj.setdefault(gj, []).append(ga["global_arc_id"])
    local_terminals = 0
    for gj in global_junctions:
        deg = len(adj.get(gj["global_junction_id"], []))
        gj["local_junction_degree"] = deg
        if deg == 1:
            local_terminals += 1

    # 弧间重叠关系与 canonical 消费映射前置到拓扑构建之前
    # （GPT P1-4 全面复核 P0-2）：关系先算、消费映射先定，拓扑
    # 与长度再按去重后几何区间消费，不再"先建全部子段再报告"。
    obs_len_by_id = {a["observation_id"]: a["length_px"] for a in arcs}
    arc_relations = build_arc_overlap_relations(
        global_arcs, continuation_edges, obs_len_by_id)
    canonical_map = build_canonical_consumption(
        global_arcs, arc_relations, global_junctions)
    # 眼圈节点切点（Q9 分段点）：全局节点投影到最近全局弧，距弧
    # <=STITCH_NODE_ATTACH_MAX_UNITS 才作切点（超限不强挂，同
    # node_attach 口径）；切段在 build_segment_topology 内完成。
    node_cuts = {}
    node_cut_skipped = []
    if config.SEM_CLIP_SEGMENT_POINT:
        for gn in global_nodes:
            # 竞争未裁决的眼圈不切段（与交点 P0-3 同口径，审查🟡-6）
            if gn.get("merge_status") in ("ambiguous", "conflict"):
                node_cut_skipped.append({
                    "global_node_id": gn["global_node_id"],
                    "reason": "眼圈节点竞争未裁决（merge_status=%s），不切段（Q9门控）"
                              % gn.get("merge_status")})
                continue
            projs = []
            for ga in global_arcs:
                proj = project_point_to_polyline(
                    gn["drawing"], ga["points_drawing"])
                if proj is not None:
                    projs.append((proj["dist_units"], ga["global_arc_id"], proj))
            projs.sort(key=lambda t: t[0])
            # 两弧投影相近拒识不切（R24，审查🟡-2）；但投影点近乎
            # 重合（<=曲线级容差 0.375 单位）说明是同一物理线的
            # 重复观测弧（covered/duplicate 双生弧），不算竞争，
            # 切最近弧（消费映射去重）。门收紧见审查🟡R-2。判据
            # 抽到 semantics_q5q11.judge_eyelet_cut（行为不变，
            # 2026-12-05 逐图确认 C02 后可测化；GN002 型眼中心距
            # 两弧均约 2.03 单位、投影点距 2.85 单位，仍拒识残留，
            # 须等经区弧接续后才切，见落地报告）。
            twin_tol = config.STITCH_CURVE_CHAMFER_MAX_PX / PPU
            proj_sep = None
            if len(projs) > 1:
                p0 = projs[0][2]["projection"]
                p1 = projs[1][2]["projection"]
                proj_sep = math.hypot(p0[0] - p1[0], p0[1] - p1[1])
            verdict = semantics_q5q11.judge_eyelet_cut(
                projs[0][0] if projs else None,
                projs[1][0] if len(projs) > 1 else None,
                proj_sep,
                config.STITCH_NODE_ATTACH_MAX_UNITS,
                config.CANDIDATE_CLOSE_RATIO, twin_tol)
            if not verdict["cut"]:
                if projs and projs[0][0] <= config.STITCH_NODE_ATTACH_MAX_UNITS:
                    node_cut_skipped.append({
                        "global_node_id": gn["global_node_id"],
                        "reason": verdict["reason"]})
                continue
            best = (projs[0][1], projs[0][2])
            node_cuts.setdefault(best[0], []).append(
                (best[1]["arc_length_pos_px"], gn["global_node_id"]))
    topo = build_segment_topology(global_arcs, global_junctions,
                                  continuation_edges,
                                  canonical_map=canonical_map,
                                  node_cuts=node_cuts)
    # 区-弧关系与经区候选接续（R2，P0-2 第 3/4 条）
    zone_arc_relations, zone_relation_counts = build_zone_arc_relations(
        global_zones, global_arcs)
    rep_obs_by_ga = {}
    obs_by_id = {a["observation_id"]: a for a in all_obs["arcs"]}
    for ga in global_arcs:
        rep_obs_by_ga[ga["global_arc_id"]] = obs_by_id.get(
            ga["rep_observation"], {})
    zone_continuations = build_zone_continuations(
        global_zones, global_arcs, zone_arc_relations, rep_obs_by_ga)
    virtual_junctions = topo["virtual_junctions"]
    canonical_junctions = topo["canonical_junctions"]
    arc_segments = topo["arc_segments"]
    seg_adj = topo["seg_adj"]
    vertex_members = topo["vertex_members"]
    vertex_degree = topo["vertex_degree"]
    gj_by_id = {g["global_junction_id"]: g for g in global_junctions}
    vj_by_id = {v["virtual_junction_id"]: v for v in virtual_junctions}
    cj_by_id = {c["canonical_junction_id"]: c
                for c in canonical_junctions}
    ga_by_id = {g["global_arc_id"]: g for g in global_arcs}
    seg_by_id = {s["segment_id"]: s for s in arc_segments}

    def _tv_of(vid):
        for tv, members in vertex_members.items():
            if vid in members:
                return tv
        return vid

    for gj in global_junctions:
        tv = _tv_of(gj["global_junction_id"])
        gj["traversal_vertex"] = tv
        gj["global_topology_degree"] = vertex_degree.get(tv, 0)
        if gj["merge_status"] in ("ambiguous", "conflict"):
            # P0-3：不作正式遍历顶点，子段端各取独立顶点（度数按
            # 各独立顶点计入 terminals，本字段只作标记）
            gj["traversal_blocked"] = True
            gj["traversal_block_reason"] = (
                "%s 交点竞争未裁决，不合并为正式遍历顶点；入射子段端"
                "各取独立顶点，候选关系保留在 candidate_edges.junctions"
                % gj["merge_status"])
    for vj in virtual_junctions:
        tv = _tv_of(vj["virtual_junction_id"])
        vj["traversal_vertex"] = tv
        vj["global_topology_degree"] = vertex_degree.get(tv, 0)
    for cj in canonical_junctions:
        tv = _tv_of(cj["canonical_junction_id"])
        cj["traversal_vertex"] = tv
        cj["global_topology_degree"] = vertex_degree.get(tv, 0)

    def _vertex_drawing(tv):
        for m in vertex_members.get(tv, [tv]):
            if m in gj_by_id:
                return gj_by_id[m]["drawing"]
            if m in vj_by_id:
                return vj_by_id[m]["point_drawing"]
            if m in cj_by_id:
                return cj_by_id[m]["point_drawing"]
        return None

    terminals = []
    for tv in sorted(vertex_degree):
        if vertex_degree[tv] == 1:
            terminals.append({
                "vertex": tv, "member_ids": vertex_members.get(tv, [tv]),
                "drawing": _vertex_drawing(tv),
                "degree_caliber": "global_topology_degree（segment 图，"
                                  "含 BX 接续并顶点后）"})

    # 路径序列：segment 邻接图上的极大链（不算主干 R57）。子段间
    # 连接：同弧相邻子段经虚拟节点确定连续；恰两子段端入射的
    # 遍历顶点（度数 2 交点/端-端接续并顶点）相接；candidate
    # 接续边不进遍历（未确认不强连）。序列状态继承组成弧/交点/
    # 虚拟节点/接续边状态（P1-4）：任一关键连接未确认，序列不得
    # 标 confirmed（本轮 confirmed 恒 0）。
    sequences = build_path_sequences(
        arc_segments, seg_adj, vertex_members, gj_by_id, vj_by_id,
        continuation_edges, cj_by_id=cj_by_id)

    unconnected = []
    for ga in global_arcs:
        if ga["merge_status"] in ("conflict", "ambiguous"):
            unconnected.append({"kind": "global_arc", "id": ga["global_arc_id"],
                                "reason": ga["status_reason"],
                                "source_observations": ga["source_observations"]})
    for gj in global_junctions:
        if gj["merge_status"] in ("conflict", "ambiguous"):
            unconnected.append({"kind": "global_junction",
                                "id": gj["global_junction_id"],
                                "reason": gj["status_reason"],
                                "source_observations": gj["source_observations"]})
    for t in tiles:
        for c in t["json"]["channels"]:
            if c["status"].startswith("阻断"):
                unconnected.append({
                    "kind": "clip_zone_blocked",
                    "id": "%s:%s:%s" % (t["run_id"], t["tile"], c["zone_id"]),
                    "reason": c["status"]})
    for e in arc_edges:
        if e["status"] == "rejected":
            unconnected.append({"kind": "arc_candidate_rejected",
                                "id": e["a"] + " <-> " + e["b"],
                                "reason": "; ".join(e["evidence"]["fail_reasons"])})
    for ce in continuation_edges:
        if ce["status"] == "candidate":
            unconnected.append({"kind": "continuation_candidate",
                                "id": ce["continuation_id"],
                                "reason": ce["status_reason"],
                                "source_observations": [ce["arc_a"], ce["arc_b"]]})
    # P0-1/P0-2/P0-3 拓扑消费门阻断：probable 边因 VJ 证据/交点
    # 竞争/canonical 消费未进遍历，未连接端点与阻断原因入清单
    for tb in topo["topology_blocked"]:
        unconnected.append({
            "kind": "continuation_topology_blocked",
            "id": tb["continuation_id"],
            "reason": tb["reason"],
            "blocked_kind": tb["kind"],
            "blocked_virtual_junction_ids":
                tb["blocked_virtual_junction_ids"],
            "unconnected_endpoints": tb["endpoints"]})
    # canonical 消费降级（歧义/不可安全迁移）：关系保留两弧待裁决
    for br in canonical_map.get("blocked_relations", []):
        unconnected.append({
            "kind": "canonical_relation_blocked",
            "id": br["relation_id"],
            "reason": br["reason"],
            "blocked_status": br["status"],
            "covered_arc": br["covered_arc"],
            "canonical_arc": br["canonical_arc"]})
    for r in bx_records:
        if r["outcome"] == "unmatched":
            unconnected.append({"kind": "bx_unmatched", "id": r["bx_a"],
                                "reason": r.get("reason") or "无对侧接续候选"})

    # 眼圈节点挂弧登记（Q9已定2026-12-05：卡扣是分段点，弧已在
    # build_segment_topology 按投影切点切段，见 node_cut_vertices）：
    # 节点中心到弧折线最近投影（GPT R55 第二轮复核 P1-2），超
    # STITCH_NODE_ATTACH_MAX_UNITS 记 unattached 不强挂、不切段。
    cut_vertex_of = {nc["global_node_id"]: nc["cut_vertex"]
                     for nc in topo.get("node_cut_vertices", [])}
    cut_skipped_of = {s["global_node_id"]: s["reason"]
                      for s in node_cut_skipped}
    node_attach = []
    for gn in global_nodes:
        p = gn["drawing"]
        best = None
        for ga in global_arcs:
            proj = project_point_to_polyline(p, ga["points_drawing"])
            if proj is None:
                continue
            if best is None or proj["dist_units"] < best[1]["dist_units"]:
                best = (ga["global_arc_id"], proj)
        if best is None:
            node_attach.append({"global_node_id": gn["global_node_id"],
                                "attach_status": "unattached",
                                "attached_global_arc": None,
                                "reason": "无全局弧可投影"})
            continue
        gid, proj = best
        attached = proj["dist_units"] <= config.STITCH_NODE_ATTACH_MAX_UNITS
        att_segs = []
        if attached:
            for s in arc_segments:
                if s["global_arc_id"] == gid and \
                        s["interval_px"][0] - 0.05 <= proj["arc_length_pos_px"] \
                        <= s["interval_px"][1] + 0.05:
                    att_segs.append(s["segment_id"])
        node_attach.append({
            "global_node_id": gn["global_node_id"],
            "attach_status": "attached" if attached else "unattached",
            "is_segment_point": bool(config.SEM_CLIP_SEGMENT_POINT)
            and gn["global_node_id"] not in cut_skipped_of,
            "cut_skipped_reason": cut_skipped_of.get(gn["global_node_id"]),
            "cut_vertex": cut_vertex_of.get(gn["global_node_id"]),
            "attached_global_arc": gid if attached else None,
            "attached_segment": att_segs[0] if att_segs else None,
            "attached_segments": att_segs,
            "nearest_global_arc": gid,
            "min_dist_units": round(proj["dist_units"], 3),
            "max_attach_units": config.STITCH_NODE_ATTACH_MAX_UNITS,
            "projection_point": [round(v, 3) for v in proj["projection"]],
            "arc_length_pos_px": round(proj["arc_length_pos_px"], 1),
            "segment_index": proj["segment_index"],
            "tangent_drawing": [round(v, 3)
                                for v in proj["tangent_drawing"]],
            "reason": None if attached else
            "最近投影距 %.3f>上限%.1f单位，不强挂" % (
                proj["dist_units"], config.STITCH_NODE_ATTACH_MAX_UNITS)})
    for na in node_attach:
        if na["attach_status"] == "unattached":
            unconnected.append({"kind": "node_unattached",
                                "id": na["global_node_id"],
                                "reason": na["reason"]})
    for s in node_cut_skipped:
        unconnected.append({"kind": "node_cut_skipped",
                            "id": s["global_node_id"],
                            "reason": s["reason"]})
    for gz in global_zones:
        if gz["type_candidate"] == "non_path_region_suspected":
            unconnected.append({
                "kind": "zone_excluded_non_path",
                "id": gz["global_zone_id"],
                "reason": "成员观测全无眼圈节点/路径桩/接续证据，疑似"
                          "连接器详图等非路径区误报，标排除/待确认，"
                          "不建区节点与经区接续",
                "source_observations": gz["source_observations"]})
        if gz["merge_status"] in ("conflict", "ambiguous"):
            unconnected.append({
                "kind": "global_zone", "id": gz["global_zone_id"],
                "reason": gz["status_reason"],
                "source_observations": gz["source_observations"]})
    for zc in zone_continuations:
        if zc["status"] == "candidate":
            unconnected.append({
                "kind": "zone_continuation_candidate",
                "id": zc["zone_continuation_id"],
                "reason": zc["status_reason"],
                "source_observations": [zc["arc_a"], zc["arc_b"]]})

    result = {
        "kind": "R55_stitch_pilot",
        "note": "拼接为派生层，原始观测不可变；probable 不自动转 confirmed；"
                "无真值验收前 confirmed=0；不算主干（R57）；路径序列基于 "
                "ArcSegment+VirtualJunction 遍历（GPT a0cf9ff 复核 P0-1）",
        "degree_caliber": "local_junction_degree=弧端交点邻接数（加入 BX "
                          "接续前）；global_topology_degree=segment 图建完后"
                          "遍历顶点入射子段端数（含 BX 接续并顶点）；"
                          "terminals 按 global_topology_degree==1 统计",
        "length_caliber": "length_px_geom=代表折线几何弧长（px），与 "
                          "arc_segments/path_sequences 的 length_px 同口径，"
                          "长度绑定读此字段；length_px_rep_skel_count=rep "
                          "观测骨架像素计数，对斜线/曲线系统性偏短（实测"
                          "最大短 39%），非几何长度，不得当长度用（审查 Y-2）",
        "tiles": registry["tiles"],
        "counts": {
            "arc_observations": len(arcs), "short_arcs_excluded": len(short_arcs),
            "junction_observations": len(juncs),
            "node_observations": len(nodes), "zone_observations": len(all_obs["zones"]),
            "bx_observations": len(bxs),
            "global_arcs": len(global_arcs),
            "global_junctions": len(global_junctions),
            "global_nodes": len(global_nodes),
            "virtual_junctions": len(virtual_junctions),
            "canonical_junctions": len(canonical_junctions),
            "canonical_relations_blocked":
                len(canonical_map.get("blocked_relations", [])),
            "arc_segments": len(arc_segments),
            "path_sequences": len(sequences), "terminals": len(terminals),
            "terminals_local_caliber": local_terminals,
            "unconnected_items": len(unconnected),
            "junction_candidate_edges": len(junction_edges),
            "junction_edges_rejected": sum(
                1 for e in junction_edges if e["status"] == "rejected"),
            "bx_associated": sum(1 for v in bx_assoc.values()
                                 if v["arc"] is not None),
            "continuation_edges": len(continuation_edges),
            "continuation_probable": sum(
                1 for c in continuation_edges if c["status"] == "probable"),
            "continuation_candidate": sum(
                1 for c in continuation_edges if c["status"] == "candidate"),
            "continuation_conflict_groups": len(cont_conflict_groups),
            "continuation_downgraded": sum(
                1 for c in continuation_edges if "global_conflict" in c),
            "continuation_topology_blocked": len(topo["topology_blocked"]),
            "segments_canonical_consumed": sum(
                1 for s in arc_segments if s.get("canonical_consumed")),
            "arc_overlap_relations": len(arc_relations),
            "relation_counts": {
                r: sum(1 for x in arc_relations if x["relation"] == r)
                for r in ("duplicate", "covered_by", "partial_overlap",
                          "none")},
            "global_zones": len(global_zones),
            "zones_excluded_non_path": sum(
                1 for g in global_zones
                if g["type_candidate"] == "non_path_region_suspected"),
            "zone_candidate_edges": len(zone_edges),
            "zone_edges_rejected": sum(
                1 for e in zone_edges if e["status"] == "rejected"),
            "zone_arc_relations": len(zone_arc_relations),
            "zone_relation_counts": zone_relation_counts,
            "zone_continuations": len(zone_continuations),
            "zone_continuation_probable": sum(
                1 for z in zone_continuations if z["status"] == "probable"),
            "zone_continuation_candidate": sum(
                1 for z in zone_continuations if z["status"] == "candidate"),
            "nodes_attached": sum(1 for n in node_attach
                                  if n["attach_status"] == "attached"),
            "nodes_unattached": sum(1 for n in node_attach
                                    if n["attach_status"] == "unattached"),
            "sequence_status_counts": {
                s: sum(1 for x in sequences if x["sequence_status"] == s)
                for s in ("confirmed", "probable", "candidate")},
        },
        "candidate_edges": {"nodes": node_edges, "arcs": arc_edges,
                            "junctions": junction_edges, "bx": bx_edges,
                            "zones": zone_edges},
        "global_zones": global_zones,
        "zone_arc_relations": zone_arc_relations,
        "zone_continuations": zone_continuations,
        "zone_caliber": "全局卡扣区（R2，GPT R55 第二轮复核 P0-2）："
                        "对应召回=中心距<=%.0f 单位或 bbox 重叠；"
                        "compatible=bbox IoU>=%.2f 或较小者包含>=%.2f、"
                        "尺寸差<=%dpx（碎片豁免）、邻近路径方向一致"
                        "（两侧有路径桩切线时任一对方向差<=%.0f°）、"
                        "结构化状态不矛盾（blocked=未证不是反证，仅 "
                        "reconnected 与 uncut 阳性机制互斥才拒；"
                        "stub_count 只作证据不作硬门）；类型候选 "
                        "clip_zone=任一成员有眼圈"
                        "节点/路径桩/接续证据，non_path_region_"
                        "suspected=全无（排除/待确认，不建区节点与"
                        "经区接续）；区-弧关系按代表折线相对区 bbox "
                        "几何分五类（passes_through/enters/leaves/"
                        "near_only/none，另 inside_zone=整弧在区内；"
                        "enters/leaves 以折线点序为参照）；经区接续与 "
                        "BX 接续同状态体系（candidate/probable/"
                        "confirmed，confirmed 恒 0），区内几何未观测，"
                        "本轮不进遍历" % (
                            config.STITCH_ZONE_RECALL_TOL_UNITS,
                            config.STITCH_ZONE_IOU_MIN,
                            config.STITCH_ZONE_CONTAIN_MIN,
                            config.STITCH_ZONE_SIZE_DIFF_MAX_PX,
                            config.STITCH_ZONE_CONT_TANGENT_MAX_DEG),
        "bx_associations": {
            k: {"arc": v["arc"]["observation_id"] if v["arc"] else None,
                "end": v["end"],
                "endpoint_to_bx_dist_units":
                    v["endpoint_to_bx_dist_units"],
                "reason": v["reason"]} for k, v in bx_assoc.items()},
        "continuation_edges": continuation_edges,
        "continuation_conflict_groups": cont_conflict_groups,
        "conflict_caliber": "跨 BX 全局冲突裁决（GPT 第三轮复核 P1-4）："
                            "同一 (global_arc, 端点) 或同一弧内部附着位置差 "
                            "<=%.0fpx 被 >=2 条接续边竞争 → 冲突组，组内 "
                            "probable 全部降 candidate（不得同时 probable，"
                            "无真值不强选）；内部不同位置真实多接入不互斥；"
                            "证据排序只供复核；边侧回指 conflict_group_ids "
                            "为列表（一边可属多组），global_conflict."
                            "group_ids 与之同步" % config.STITCH_CONT_CONFLICT_POS_TOL_PX,
        "arc_overlap_relations": arc_relations,
        "canonical_consumption": canonical_map,
        "topology_blocked": topo["topology_blocked"],
        "relation_caliber": "duplicate=两侧覆盖比例均>=%.2f；covered_by="
                            "短弧被长弧完全包含（covered_arc 被包含、"
                            "canonical_arc 为规范几何）；partial_overlap="
                            "双侧部分重叠（输出双侧重叠/未重叠区间与方向"
                            "对应）。canonical 选择：covered_by 取包含弧；"
                            "duplicate 按几何质量（来源观测数→几何长度→"
                            "id 小者），理由见 canonical_selection_reason。"
                            "消费（P0-2/P0-A/P0-B）：被覆盖弧按覆盖弧长"
                            "区间消费——区间内子段不进遍历不计长，区间"
                            "外独有尾段保留遍历并经 CanonicalJunction"
                            "（canonical_junctions）接入 canonical；"
                            "被覆盖端交点另有入射弧时切段迁移入射关系，"
                            "不可安全迁移或 overlap 歧义的关系降级 "
                            "blocked 不消费（canonical_consumption."
                            "blocked_relations），端点元数据经 "
                            "endpoint_map 保留；partial_overlap 低质量侧重叠量计入"
                            "子段 overlap_duplicate_length_px，序列长度"
                            "另出 length_px_deduped。长度三指标：single_"
                            "path_length_px=规范几何单条路径长度；"
                            "geometric_union_length_px=两弧并集长度；"
                            "source_observations_cumulative_length_px="
                            "来源观测累计（观测口径，不得当路径长度用）"
                            % config.STITCH_COVER_FRAC_MIN,
        "global_nodes": global_nodes, "global_junctions": global_junctions,
        "node_cut_vertices": topo.get("node_cut_vertices", []),
        "virtual_junctions": virtual_junctions,
        "canonical_junctions": canonical_junctions,
        "global_arcs": global_arcs, "arc_segments": arc_segments,
        "node_attach": node_attach,
        "node_cut_skipped": node_cut_skipped,
        "path_sequences": sequences, "branch_terminals": terminals,
        "unconnected": unconnected,
        "status_counts": {
            "arcs": _count_status(global_arcs), "junctions": _count_status(global_junctions),
            "nodes": _count_status(global_nodes),
            "zones": _count_status(global_zones)},
    }
    (OUT / "observation_registry.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / result_filename(len(tiles))).write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    draw_redraw(tiles, global_arcs, global_junctions, global_nodes,
                bxs, continuation_edges, arc_segments, virtual_junctions,
                global_zones)
    print(json.dumps(result["counts"], ensure_ascii=False))
    print(json.dumps(result["status_counts"], ensure_ascii=False))


def _count_status(items):
    out = {}
    for x in items:
        out[x["merge_status"]] = out.get(x["merge_status"], 0) + 1
    return out


COLORS = {"confirmed_match": (0, 180, 0), "probable_match": (255, 120, 0),
          "ambiguous": (0, 200, 220), "conflict": (0, 0, 255),
          "unmatched": (150, 150, 150)}


def result_filename(n_tiles):
    """拼接结果文件名按块数定权威名（GPT 第九轮 P2-02 冷读🟡-2）：
    65 块→STITCH_RESULT_65_REL、14 块→基线名、其余按块数命名；
    不再写旧同名 stitch_result.json（现为存根）。"""
    if n_tiles == 65:
        return Path(config.STITCH_RESULT_65_REL).name
    if n_tiles == 14:
        return Path(config.STITCH_RESULT_14TILES_BASELINE_REL).name
    return "stitch_result_%dtiles.json" % n_tiles


def redraw_filename(n_tiles):
    """回绘图文件名：14 块→基线名，其余 stitch_redraw.png。"""
    if n_tiles == 14:
        return Path(config.STITCH_REDRAW_14TILES_BASELINE_REL).name
    return "stitch_redraw.png"


def draw_redraw(tiles, global_arcs, global_junctions, global_nodes,
                bxs=(), continuation_edges=(), arc_segments=(),
                virtual_junctions=(), global_zones=()):
    xs = [t["bbox"][0] for t in tiles] + [t["bbox"][2] for t in tiles]
    ys = [t["bbox"][1] for t in tiles] + [t["bbox"][3] for t in tiles]
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    W = int((x2 - x1) * PPU); H = int((y2 - y1) * PPU)
    canvas = np.full((H, W, 3), 255, np.uint8)
    # 底图：tileA full 图（灰）拼贴预览，仅作参照
    base = ROOT / "qa/tiles/T_r01_c02/T_r01_c02_full_8px.png"
    for t in tiles:
        b = t["bbox"]
        ox = int((b[0] - x1) * PPU); oy = int((y2 - b[3]) * PPU)
        cv2.rectangle(canvas, (ox, oy), (ox + int((b[2] - b[0]) * PPU),
                                         oy + int((b[3] - b[1]) * PPU)),
                      (220, 220, 220), 1)
        cv2.putText(canvas, t["tile"], (ox + 6, oy + 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (180, 180, 180), 1)

    def to_px(p):
        return (int((p[0] - x1) * PPU), int((y2 - p[1]) * PPU))

    # 全局卡扣区（R2）：bbox 矩形按 merge_status 着色 + GZ 编号；
    # 排除区（non_path_region_suspected）红色粗框 + EXC 标记
    for gz in global_zones:
        bb = gz["bbox_drawing"]
        excluded = gz["type_candidate"] == "non_path_region_suspected"
        col = (0, 0, 255) if excluded else COLORS[gz["merge_status"]]
        cv2.rectangle(canvas, to_px([bb[0], bb[3]]), to_px([bb[2], bb[1]]),
                      col, 3 if excluded else 2)
        lx, ly = to_px([bb[0], bb[3]])
        cv2.putText(canvas, gz["global_zone_id"] + (" EXC" if excluded
                                                     else ""),
                    (lx + 2, ly - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
    # 子段按所属全局弧状态着色（segment 级回绘，P0-1）；无子段时
    # 回退整弧绘制
    if arc_segments:
        ga_status = {g["global_arc_id"]: g["merge_status"]
                     for g in global_arcs}
        for s in arc_segments:
            col = COLORS[ga_status[s["global_arc_id"]]]
            pts = np.array([to_px(p) for p in s["points_drawing"]], np.int32)
            if len(pts) >= 2:
                cv2.polylines(canvas, [pts], False, col, 2)
    else:
        for ga in global_arcs:
            col = COLORS[ga["merge_status"]]
            pts = np.array([to_px(p) for p in ga["points_drawing"]], np.int32)
            if len(pts) >= 2:
                cv2.polylines(canvas, [pts], False, col, 2)
    for gj in global_junctions:
        cv2.circle(canvas, to_px(gj["drawing"]), 6, COLORS[gj["merge_status"]], -1)
    # 虚拟节点（青色 X + 编号，P0-1）
    for vj in virtual_junctions:
        cx, cy = to_px(vj["point_drawing"])
        cv2.drawMarker(canvas, (cx, cy), (255, 255, 0),
                       cv2.MARKER_TILTED_CROSS, 16, 2)
        cv2.putText(canvas, vj["virtual_junction_id"], (cx + 6, cy - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 180, 0), 1)
    for gn in global_nodes:
        cv2.circle(canvas, to_px(gn["drawing"]), 10, COLORS[gn["merge_status"]], 2)
    # BX 观测点（品红菱形）与接续边（品红连线+编号，P0-1）
    bx_by_id = {b["observation_id"]: b for b in bxs}
    for b in bxs:
        cx, cy = to_px(b["drawing"])
        cv2.drawMarker(canvas, (cx, cy), (255, 0, 255),
                       cv2.MARKER_DIAMOND, 12, 2)
    for ce in continuation_edges:
        pa = bx_by_id[ce["bx_a"]]["drawing"]
        pb = bx_by_id[ce["bx_b"]]["drawing"] if ce["bx_b"] \
            else ce["bx_b_virtual_point"]
        col = (255, 0, 255) if ce["status"] == "probable" else (200, 160, 200)
        cv2.line(canvas, to_px(pa), to_px(pb), col, 2)
        mx, my = to_px([(pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2])
        cv2.putText(canvas, ce["continuation_id"], (mx + 4, my - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 1)
    legend = [("confirmed", COLORS["confirmed_match"]),
              ("probable", COLORS["probable_match"]),
              ("ambiguous", COLORS["ambiguous"]),
              ("conflict", COLORS["conflict"]),
              ("unmatched", COLORS["unmatched"])]
    for i, (name, col) in enumerate(legend):
        y = 30 + i * 26
        cv2.line(canvas, (10, y), (50, y), col, 3)
        cv2.putText(canvas, name, (56, y + 5), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (0, 0, 0), 1)
    cv2.imwrite(str(OUT / redraw_filename(len(tiles))), canvas)
    # CZ07 区域放大裁图（眼圈节点整图坐标 26778.0, 547.9 ±60 单位，
    # 含 CE005(y534)/CE006(y594) 两接续点）
    cx, cy = to_px([26778.0, 547.9])
    r = int(60 * PPU)
    crop = canvas[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
    cv2.imwrite(str(OUT / "stitch_redraw_cz07_crop.png"), crop)


if __name__ == "__main__":
    import argparse
    _ap = argparse.ArgumentParser(
        description="R55 跨块拼接原型（入口带 eligibility "
                    "fail-closed 门禁，GPT 第三轮复审 P1-05）")
    _ap.add_argument("--eligibility-manifest", default=None,
                     help="eligibility manifest 路径（缺省 "
                          "config.STITCH_ELIGIBILITY_MANIFEST_REL；"
                          "只改路径，不可跳过门禁）")
    _ap.add_argument("--out-dir", default=None,
                     help="输出目录（缺省 qa/stitch_pilot/）")
    _ap.add_argument("--tile", action="append", default=None,
                     help="tile_id（须在 TILES 中），可重复；"
                          "缺省请求全部 TILES")
    _args = _ap.parse_args()
    _req = None
    if _args.tile:
        _map = dict(TILES)
        _unknown = [t for t in _args.tile if t not in _map]
        if _unknown:
            raise SystemExit("未知 tile（不在 TILES）: %s" % _unknown)
        _req = [(t, _map[t]) for t in _args.tile]
    try:
        main(tiles=_req,
             manifest_path=_args.eligibility_manifest,
             out_dir=_args.out_dir)
    except PreflightError as _e:
        print(str(_e), file=sys.stderr)
        raise SystemExit(2)
