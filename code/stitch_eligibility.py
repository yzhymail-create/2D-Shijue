# -*- coding: utf-8 -*-
"""拼接输入逐块可用性门禁（2026-12-05，GPT 方案审核 P1-1）。

对 manifest 65 块逐块实查六项（GPT P1-1）：
1. channel_fix JSON 存在且可解析；
2. 骨架 PNG 存在非空，且文件名时间戳与 JSON run_id 对应；
3. tile bbox：boundary_continuation.tile_bbox_drawing 与
   manifest bbox_drawing 一致；
4. 输入/代码/配置溯源齐全（provenance 含输入哈希、代码完整
   SHA、配置快照哈希）；input geometry 路径/哈希字段缺失或
   为空=incomplete、文件不存在=blocked、哈希不符=blocked
   （GPT 第二轮复审 P1-01，2026-12-06）；顶层 code_version
   与 provenance.code_version_full_sha 必须严格相等（生产端
   同一变量写入），不一致=blocked（P1-02）；两字段还须分别
   是 40 位十六进制 SHA（GPT 第三轮复审 P1-04，2026-12-06）：
   空/缺失=incomplete（同上口径），非空但格式无效（unknown/
   短串/非十六进制）=blocked，大小写规范化（小写）后比较；
   provenance.version_error 非空（生产端取版本失败标记）
   =blocked；
5. boundary_continuation 必需字段（6 项）与 channels/clip_eyelet_nodes
   等 schema 字段齐全；
6. 版本一致：code_version 与本批冻结版本（65 块众数）一致，
   不一致记 version_mismatch（旧新混跑阻断，须重跑）。

输出 qa/stitch_pilot/stitch_eligibility_manifest.json：
每块 status=eligible/blocked/incomplete/version_mismatch+原因。
只有 eligible 可进拼接（扩围前门禁）。另记当前代码 HEAD：
与冻结版本不同时 rerun_required=true（GPT 顺序第 2 步重跑
基线块，见 docs/下一步方案_拼接扩围与统一管线_20261205.md）。

用法：python3 code/stitch_eligibility.py（项目根目录运行）
"""
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "qa" / "tiles" / "manifest.json"
OUT = ROOT / "qa" / "stitch_pilot" / "stitch_eligibility_manifest.json"

BC_REQUIRED = ["tile_bbox_drawing", "px_to_drawing_transform",
               "boundary_crossings", "boundary_near_segments",
               "boundary_near_nodes", "overlap_objects"]
JSON_REQUIRED = ["run_id", "code_version", "config_snapshot",
                 "provenance", "channels", "clip_eyelet_nodes",
                 "skeleton_final_png", "boundary_continuation"]
PROV_REQUIRED = ["code_version_full_sha", "input_geom_sha256",
                 "config_snapshot_sha256", "outputs"]


def sha256_file(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


# 代码版本严格格式（GPT 第三轮复审 P1-04）：必须是 40 位十六
# 进制 Git commit SHA。生产端 run_channel_fix.get_code_version
# 与本门禁共用此定义（名称只在一处定义）。
SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def normalize_sha40(v):
    """v 是 40 位十六进制 SHA 时返回小写规范化串，否则 None。"""
    if isinstance(v, str) and SHA40_RE.fullmatch(v):
        return v.lower()
    return None


def inside_root(p):
    """路径解析后是否在项目根内（Gimi 补审高严重 a：outputs/
    skeleton/source_json 与 input_geom_path 同口径防越界）。"""
    try:
        return Path(p).resolve().is_relative_to(ROOT.resolve())
    except Exception:
        return False


def current_head():
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT),
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None


def code_tree_sha(root=None):
    """当前 HEAD 的 code/ 子树指纹（GPT 第五轮 P1-08）。

    manifest 自身是跟踪文件、生成后会被提交使 HEAD 前移，
    故正式基线标识改用不自引用的 code 树指纹：只提交
    manifest/docs 不改变它，改任何 code/ 文件必改变它。
    取不到（非仓库/无 code 目录/git 失败）返回 None，
    调用方 fail-closed。root 缺省为项目根（双查整改：
    显式 root 时不得混仓查全局 ROOT）。"""
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD:code"],
            cwd=str(Path(root) if root is not None else ROOT),
            capture_output=True, text=True, timeout=10,
            check=True).stdout.strip().lower()
    except Exception:
        return None


# 正式基线 clean 口径（GPT 第四轮复审 P1-06，2026-12-06）：
# - 已跟踪文件修改/删除/重命名（porcelain 非 ?? 行）→ dirty；
# - 未跟踪文件位于 code/ 下（可能被 import 或作配置，HEAD
#   无法证明执行代码）→ dirty，逐个列名；
# - 其余未跟踪文件（qa/、output/ 等产物目录）只计数不判
#   dirty——它们是被哈希登记的产物，不是执行代码。
CLEAN_DEFINITION = ("已跟踪修改/删除/重命名=dirty；未跟踪且位于 "
                    "code/ 下=dirty（逐个列 git_untracked_code_files）；"
                    "其余未跟踪（qa/output 产物，含 qa 驱动脚本——"
                    "仅选 tile/输出目录，tile 仍经拼接入口 preflight"
                    "逐项校验）只计数不判 dirty；git_untracked_count "
                    "只计非 code/ 未跟踪，与旧口径（全部 ??）不可"
                    "直接比")


def classify_porcelain(lines):
    """git status --porcelain 行 → (dirty, untracked_code, untracked_n)。

    dirty=已跟踪改动行原文列表；untracked_code=code/ 下未跟踪
    路径列表；untracked_n=其余未跟踪计数。"""
    dirty, untracked_code, untracked_n = [], [], 0
    for l in lines:
        if l.startswith("??"):
            path = l[3:].strip().strip('"')
            if path.startswith("code/"):
                untracked_code.append(path)
            else:
                untracked_n += 1
        elif l.strip():
            dirty.append(l)
    return dirty, untracked_code, untracked_n


def git_status_porcelain():
    """跑 git status 并分类（P1-06 + Gimi 双查高严重）。

    check=True + -unormal：非零退出（非仓库/.git 损坏/
    index.lock）走 except 置 dirty，不得因 stdout 为空静默判
    clean；-unormal 防 status.showUntrackedFiles=no 藏文件。
    返回 (dirty, untracked_code, untracked_n)。"""
    try:
        _porc = subprocess.run(
            ["git", "status", "--porcelain", "-unormal"],
            cwd=str(ROOT), capture_output=True, text=True,
            timeout=10, check=True).stdout.splitlines()
        return classify_porcelain(_porc)
    except Exception:
        return ["<git status 失败>"], [], -1


def code_tree_sha_of(rev, root=None):
    """指定 rev 的 code/ 子树指纹（P1-08 锚定冻结版本用）。

    rev 非 40 位 SHA 或对象不存在返回 None（调用方
    fail-closed）。root 缺省为项目根。"""
    if not normalize_sha40(rev):
        return None
    try:
        _base = str(Path(root) if root is not None else ROOT)
        _sha = subprocess.run(
            ["git", "rev-parse", "%s:code" % rev], cwd=_base,
            capture_output=True, text=True, timeout=10,
            check=True).stdout.strip().lower()
        _t = subprocess.run(
            ["git", "cat-file", "-t", _sha], cwd=_base,
            capture_output=True, text=True, timeout=10)
        return _sha if _t.returncode == 0 \
            and _t.stdout.strip() == "tree" else None
    except Exception:
        return None


def load_commit_mapping(root=None):
    """读结构化本地↔远程提交映射（GPT 第六轮 P1-09）。

    文件 qa/stitch_pilot/commit_mapping.json（路径名只在
    config.py 一处定义 COMMIT_MAPPING_REL）。返回
    (entries, error)：文件缺失/不可解析/结构畸形时
    entries=None、error 非空，调用方 fail-closed。全表
    预校验（双查整改）：每条须为 dict 且 local_sha/
    code_tree_sha 为 40 位、local_sha 全表唯一、remote_sha
    与 remote_code_tree_sha 及 frozen_tree_witness_remote_sha
    （GPT 第七轮 P2-10 冻结树见证远程提交）非空时须 40 位，
    任一不合整表拒绝。生成端与门禁端共用本函数，名称只
    在此一处定义。"""
    try:
        import config
        base = Path(root) if root is not None else ROOT
        p = base / config.COMMIT_MAPPING_REL
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)
    if not isinstance(doc, dict) \
            or doc.get("kind") != "commit_mapping" \
            or not isinstance(doc.get("entries"), list):
        return None, "映射文件结构畸形（kind/entries）"
    seen = set()
    for ent in doc["entries"]:
        if not isinstance(ent, dict):
            return None, "映射条目非 dict: %r" % (ent,)
        _ls = normalize_sha40(ent.get("local_sha"))
        if not _ls or not normalize_sha40(ent.get("code_tree_sha")):
            return None, "映射条目 local_sha/code_tree_sha 非" \
                " 40 位: %r" % (ent,)
        if _ls in seen:
            return None, "映射 local_sha 重复（歧义）: %s" % _ls
        seen.add(_ls)
        for _k in ("remote_sha", "remote_code_tree_sha",
                   "frozen_tree_witness_remote_sha"):
            _v = ent.get(_k)
            if _v is not None and not normalize_sha40(_v):
                return None, "映射条目 %s 非 40 位: %r" % (_k, _v)
    return doc["entries"], None


def lookup_mapping_entry(entries, local_sha):
    """按 local_sha 查唯一映射条目（P1-09）。

    返回 (entry, error)：无条目或多于一条（歧义）→ error
    非空；条目 code_tree_sha 非 40 位 → error。local_sha
    先规范化（小写 40 位）再比。"""
    norm = normalize_sha40(local_sha)
    if not norm:
        return None, "local_sha 非 40 位十六进制 SHA: %r" % (local_sha,)
    hits = [e for e in (entries or [])
            if isinstance(e, dict)
            and normalize_sha40(e.get("local_sha")) == norm]
    if not hits:
        return None, "映射中无 local_sha=%s 条目" % norm
    if len(hits) > 1:
        return None, "映射中 local_sha=%s 有 %d 条（歧义）" \
            % (norm, len(hits))
    ent = hits[0]
    if not normalize_sha40(ent.get("code_tree_sha")):
        return None, "映射条目 code_tree_sha 非 40 位: %r" \
            % (ent.get("code_tree_sha"),)
    return ent, None


def resolve_frozen_tree(frozen, root=None):
    """冻结版本 code 树指纹两级解析（GPT 第六轮 P1-09）。

    一级：本地冻结 commit 对象存在 →
    code_tree_sha_of(frozen)（git rev-parse <frozen>:code）。
    二级：对象不存在（全新 clone 无原机本地对象）→ 查
    结构化映射唯一条目的 code_tree_sha（内容寻址对象
    标识，可独立复算）。两级都无返回 (None, None, error)；
    成功返回 (tree_sha, mapping_entry_or_None, None)。"""
    tree = code_tree_sha_of(frozen, root) if frozen else None
    if tree:
        return tree, None, None
    entries, err = load_commit_mapping(root)
    if err:
        return None, None, "冻结对象不可解析且映射不可用: " + err
    ent, err = lookup_mapping_entry(entries, frozen)
    if err:
        return None, None, "冻结对象不可解析且映射无唯一条目: " + err
    return normalize_sha40(ent["code_tree_sha"]), ent, None


def compute_rerun_required(head, frozen, git_clean,
                           head_tree=None, frozen_tree=None):
    """正式基线有效性（P1-06，P1-08 树指纹口径）：工作区
    clean 且代码基线一致才无需重跑；任一不成立一律 True
    （fail-closed）。给了树指纹时比 code 树（只提交
    manifest/docs 的 HEAD 前移不误判重跑，与入口同口径）；
    未给时退回 HEAD 与冻结版本严格相等。"""
    if head_tree is not None or frozen_tree is not None:
        return not (head_tree and frozen_tree
                    and head_tree == frozen_tree
                    and git_clean is True)
    return not (head and frozen and head == frozen
                and git_clean is True)


def check_tile(entry, frozen_version):
    tid = entry["tile_id"]
    reasons = []
    status = "eligible"
    sj = (entry.get("stats") or {}).get("source_json")
    info = {"tile_id": tid, "source_json": sj}
    if not sj:
        return {**info, "status": "incomplete",
                "reasons": ["manifest 无 source_json"]}
    jp = ROOT / sj
    if not inside_root(jp):
        return {**info, "status": "blocked",
                "reasons": [f"source_json 解析后不在项目根内: {sj}"]}
    if not jp.is_file():
        return {**info, "status": "blocked",
                "reasons": ["channel_fix JSON 不存在"]}
    try:
        d = json.loads(jp.read_text(encoding="utf-8"))
    except Exception as e:
        return {**info, "status": "blocked",
                "reasons": [f"channel_fix JSON 不可解析: {e}"]}
    info["run_id"] = d.get("run_id")
    info["code_version"] = d.get("code_version")
    info["json_sha256"] = sha256_file(jp)
    missing = [k for k in JSON_REQUIRED if k not in d]
    if missing:
        status = "incomplete"
        reasons.append(f"JSON 缺字段: {missing}")
    # 顶层字符串字段值为空同样不算通过（双查整改 2026-12-06：
    # code_version="" 时交叉校验会跳过、frozen=None 时曾真放行）
    empty_top = [k for k in ("run_id", "code_version",
                             "skeleton_final_png")
                 if k in d and (not isinstance(d[k], str) or not d[k])]
    if empty_top:
        if status == "eligible":
            status = "incomplete"
        reasons.append(f"JSON 字段值为空或非字符串: {empty_top}")
    bc = d.get("boundary_continuation") or {}
    bc_missing = [k for k in BC_REQUIRED if k not in bc]
    if bc_missing:
        status = "incomplete"
        reasons.append(f"boundary_continuation 缺字段: {bc_missing}")
    if bc.get("tile_bbox_drawing") != entry.get("bbox_drawing"):
        status = "blocked"
        reasons.append("tile bbox 与 manifest 不一致: "
                       f"{bc.get('tile_bbox_drawing')} vs "
                       f"{entry.get('bbox_drawing')}")
    prov = d.get("provenance") or {}
    prov_missing = [k for k in PROV_REQUIRED
                    if k not in prov or prov[k] in (None, "")
                    or (k != "outputs"
                        and not isinstance(prov[k], str))]
    if prov_missing:
        if status == "eligible":
            status = "incomplete"
        reasons.append(f"provenance 缺字段或值为空: {prov_missing}")
    # 版本字段交叉校验（GPT 第二轮复审 P1-02）：生产端
    # run_channel_fix.py 同一变量 code_version 同时写入顶层
    # code_version 与 provenance.code_version_full_sha，两者必须
    # 严格相等；不一致说明产物被篡改或混版，blocked。
    # 严格格式校验（GPT 第三轮复审 P1-04）：两字段分别须是
    # 40 位十六进制 SHA；空/缺失已由上方 incomplete 口径拦截，
    # 非空但格式无效（unknown/短串/非十六进制）=blocked；
    # 相等比较在小写规范化后做。字段相等不等于版本身份有效。
    cv_top = d.get("code_version")
    cv_prov = prov.get("code_version_full_sha")
    norm_top = normalize_sha40(cv_top)
    norm_prov = normalize_sha40(cv_prov)
    if isinstance(cv_top, str) and cv_top and norm_top is None:
        status = "blocked"
        reasons.append(f"code_version 不是 40 位十六进制 SHA: "
                       f"{cv_top!r}")
    if isinstance(cv_prov, str) and cv_prov and norm_prov is None:
        status = "blocked"
        reasons.append(f"provenance.code_version_full_sha 不是 "
                       f"40 位十六进制 SHA: {cv_prov!r}")
    if norm_top and norm_prov and norm_top != norm_prov:
        status = "blocked"
        reasons.append(f"code_version 与 provenance."
                       f"code_version_full_sha 不一致: "
                       f"{cv_top} vs {cv_prov}")
    # 生产端取版本失败标记（P1-04：run_channel_fix 取 SHA 失败
    # 时 code_version 置空并记 version_error）；标记非空说明
    # 产物无可追溯代码版本，blocked（纵深防御：即便版本字段
    # 后来被填上，失败标记未清也不放行）。
    if prov.get("version_error"):
        status = "blocked"
        reasons.append(f"provenance.version_error 非空（生产端取"
                       f"代码版本失败）: {prov['version_error']}")
    # 坐标变换与 bbox 一致性（审查 2026-12-05 🟡-2：不只查存在）
    tr = bc.get("px_to_drawing_transform") or {}
    bb = entry.get("bbox_drawing") or [None] * 4
    ppu = tr.get("px_per_unit")
    if tr.get("origin_drawing") != [bb[0], bb[3]] or not ppu \
            or tr.get("image_size_px") != [int((bb[2] - bb[0]) * ppu),
                                           int((bb[3] - bb[1]) * ppu)]:
        status = "blocked"
        reasons.append(f"px_to_drawing_transform 与 bbox 不一致: {tr}")
    # 哈希重算（审查 🟡-3：不只查字段存在）
    snap = d.get("config_snapshot")
    if snap is not None and prov.get("config_snapshot_sha256"):
        calc = hashlib.sha256(json.dumps(
            snap, sort_keys=True).encode("utf-8")).hexdigest()
        if calc != prov["config_snapshot_sha256"]:
            status = "blocked"
            reasons.append("config_snapshot_sha256 重算不符")
    # input geometry 门禁（GPT 第二轮复审 P1-01）：分支完整，
    # 口径固定为——路径/哈希字段缺失或为空=incomplete；
    # 文件不存在或不是普通文件=blocked；哈希不符=blocked；
    # 文件存在且哈希重算一致才通过。不得因缺失跳过校验放行。
    geom_path = prov.get("input_geom_path")
    geom_sha = prov.get("input_geom_sha256")
    if not isinstance(geom_path, str) or not geom_path:
        if status == "eligible":
            status = "incomplete"
        reasons.append("input_geom_path 缺失、为空或非字符串")
        geom_path = ""
    if not isinstance(geom_sha, str) or not geom_sha:
        if status == "eligible":
            status = "incomplete"
        reasons.append("input_geom_sha256 缺失、为空或非字符串")
        geom_sha = ""
    if geom_path and geom_sha and Path(geom_path).is_absolute():
        # P2-01（GPT 第五轮）：provenance 路径必须相对项目根，
        # 绝对路径换机即失效，拒绝（旧产物全为原机绝对路径，
        # 须重跑后才可 eligible，不再放行）。
        status = "blocked"
        reasons.append(f"input_geom_path 为绝对路径（须相对项目"
                       f"根 POSIX 路径）: {geom_path}")
    elif geom_path and geom_sha:
        gp = ROOT / geom_path
        # 纵深防御（双查 Gimi REV-02）：解析后必须在项目根内，
        # 挡 ../ 穿越与软链指向项目外（真实数据 65/65 在根内）
        try:
            inside = gp.resolve().is_relative_to(ROOT.resolve())
        except Exception:
            inside = False
        if not inside:
            status = "blocked"
            reasons.append(f"input_geom_path 解析后不在项目根内: "
                           f"{geom_path}")
        elif not gp.is_file():
            status = "blocked"
            reasons.append(f"input_geom_path 文件不存在或非普通文件: "
                           f"{geom_path}")
        elif sha256_file(gp) != geom_sha.lower():
            status = "blocked"
            reasons.append("input_geom_sha256 重算不符")
    # 崩溃产物拦截（Gimi 补审高严重 b）：生产端正常结束才写
    # exit_code=0/finished_at/outputs，崩溃时三者为空，不得放行。
    if isinstance(prov.get("exit_code"), bool) \
            or prov.get("exit_code") != 0:
        status = "blocked"
        reasons.append(f"provenance.exit_code 非 0（崩溃或未正常"
                       f"结束）: {prov.get('exit_code')!r}")
    if not prov.get("finished_at"):
        if status == "eligible":
            status = "incomplete"
        reasons.append("provenance.finished_at 缺失或为空")
    if not prov.get("outputs"):
        if status == "eligible":
            status = "incomplete"
        reasons.append("provenance.outputs 为空（无产物登记）")
    # config_py_sha256 格式校验（Gimi 补审：记录了但从不核验；
    # 与当前 config.py 全等校验排后——旧批次 config 本就不同，
    # 版本一致性已由冻结版本门禁覆盖，此处先验格式）。
    cpy = prov.get("config_py_sha256")
    if not (isinstance(cpy, str) and re.fullmatch(r"[0-9a-fA-F]{64}", cpy)):
        if status == "eligible":
            status = "incomplete"
        reasons.append(f"config_py_sha256 缺失或非 64 位十六进制: {cpy!r}")
    for o in prov.get("outputs") or []:
        if not isinstance(o, dict) or not isinstance(o.get("path"), str):
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 项畸形（非对象或 path 非字符串）: {o!r}")
            continue
        op = ROOT / o["path"]
        if not inside_root(op):
            status = "blocked"
            reasons.append(f"outputs 路径解析后不在项目根内: {o['path']}")
        elif not op.is_file():
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 文件缺失: {o.get('path')}")
        elif not isinstance(o.get("sha256"), str) or not o["sha256"]:
            if status == "eligible":
                status = "incomplete"
            reasons.append(f"outputs 哈希字段缺失或为空: {o.get('path')}")
        elif sha256_file(op) != o["sha256"].lower():
            status = "blocked"
            reasons.append(f"outputs 哈希不符: {o.get('path')}")
    skel_name = d.get("skeleton_final_png") or ""
    skel = jp.parent / skel_name
    if skel_name and (Path(skel_name).name != skel_name
                      or not inside_root(skel)):
        status = "blocked"
        reasons.append(f"skeleton_final_png 不是纯文件名或越出"
                       f"项目根: {skel_name!r}")
    elif not skel_name or not skel.is_file() or skel.stat().st_size == 0:
        status = "blocked"
        reasons.append("骨架 PNG 不存在或为空")
    else:
        info["skeleton_png"] = str(skel.relative_to(ROOT))
        info["skeleton_sha256"] = sha256_file(skel)
        ts = (d.get("run_id") or "").replace("channel_fix_", "")
        if ts and skel_name != f"skeleton_final_{ts}.png":
            status = "blocked"
            reasons.append("骨架 PNG 文件名与 run_id 不严格对应: "
                           f"{skel_name} vs skeleton_final_{ts}.png")
    # 冻结版本比较同样在小写规范化后做（P1-04）；冻结版本本
    # 身格式无效时不判 mismatch（各块已按格式校验逐块拦截）。
    norm_frozen = normalize_sha40(frozen_version)
    if norm_frozen and norm_top != norm_frozen:
        if status == "eligible":
            status = "version_mismatch"
        reasons.append(f"code_version {d.get('code_version')} "
                       f"!= 本批冻结版本 {frozen_version}，须重跑")
    return {**info, "status": status, "reasons": reasons}


def main():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    tiles = m["tiles"]
    versions = Counter()
    for t in tiles:
        sj = (t.get("stats") or {}).get("source_json")
        if sj and (ROOT / sj).is_file():
            try:
                # 冻结众数只数合法 40 位 SHA（Gimi 补审：None/
                # unknown 不得污染选举）
                v = normalize_sha40(json.loads((ROOT / sj).read_text(
                    encoding="utf-8")).get("code_version"))
                if v:
                    versions[v] += 1
            except Exception:
                pass
    dup_ids = [tid for tid, n in Counter(
        t.get("tile_id") for t in tiles).items() if n > 1]
    frozen = versions.most_common(1)[0][0] if versions else None
    results = []
    for t in tiles:
        try:
            results.append(check_tile(t, frozen))
        except Exception as e:  # 单块畸形不得拖垮整批清单
            results.append({
                "tile_id": t.get("tile_id"),
                "source_json": (t.get("stats") or {}).get("source_json"),
                "status": "blocked",
                "reasons": [f"门禁检查异常: {type(e).__name__}: {e}"]})
    for r in results:  # 重复 tile_id 整批污染，重复者全 blocked
        if r.get("tile_id") in dup_ids:
            r["status"] = "blocked"
            r.setdefault("reasons", []).append(
                f"tile_id 在源 manifest 中重复: {r.get('tile_id')}")
    counts = Counter(r["status"] for r in results)
    head = current_head()
    # P1-06：生成时工作区状态必须记录且成为强制门禁（GPT 第
    # 四轮复审：只记录不强制不算关闭）。clean 口径见
    # CLEAN_DEFINITION；dirty 时 rerun_required=true，拼接入口
    # 另行强制 git_clean=true（stitch_pilot.preflight_tiles）。
    dirty, untracked_code, untracked_n = git_status_porcelain()
    git_clean = not dirty and not untracked_code
    # P1-08（GPT 第五轮）：正式基线标识 = code 树指纹（不自
    # 引用，提交 manifest 本身不改变它）；取不到即 rerun。
    ctree = code_tree_sha()
    # P1-09（GPT 第六轮）：冻结树指纹两级解析——本地冻结
    # commit 对象存在走 git 对象；不存在（全新 clone）走
    # 结构化映射唯一条目的 code_tree_sha 对象标识；两级
    # 都无 → None → rerun（fail-closed）。
    frozen_tree, _frozen_entry, _frozen_err = \
        resolve_frozen_tree(frozen)
    # 远程 SHA 两级都填（双查整改：原只在二级解析时填、
    # 一级恒 null 语义不可靠）：一级命中时也查映射条目。
    frozen_remote = None
    if _frozen_entry is None and frozen:
        _ents, _eerr = load_commit_mapping()
        if not _eerr:
            _frozen_entry, _eerr = lookup_mapping_entry(
                _ents, frozen)
    frozen_witness = None
    if _frozen_entry is not None:
        frozen_remote = normalize_sha40(
            _frozen_entry.get("remote_sha"))
        # P2-10（GPT 第七轮）：冻结树见证远程提交（其 :code
        # 树经核实等于冻结树指纹），门禁端运行时校验；
        # remote_sha 只是推送批次核对，不代表冻结树见证。
        frozen_witness = normalize_sha40(
            _frozen_entry.get("frozen_tree_witness_remote_sha"))
    # 映射文件哈希+冻结树对象本地存在性（双查整改：映射
    # 完整性钉住、生成端诊断字段；门禁端比对哈希且保持
    # 更严口径）。
    import config as _cfg
    _map_path = ROOT / _cfg.COMMIT_MAPPING_REL
    try:
        _map_sha = sha256_file(_map_path)
    except Exception:
        _map_sha = None
    _tree_local = None
    if frozen_tree:
        try:
            _t = subprocess.run(
                ["git", "cat-file", "-t", frozen_tree],
                cwd=str(ROOT), capture_output=True, text=True,
                timeout=10)
            _tree_local = (_t.returncode == 0
                           and _t.stdout.strip() == "tree")
        except Exception:
            _tree_local = False
    rerun_required = compute_rerun_required(
        head, frozen, git_clean, ctree, frozen_tree) or not ctree
    rerun_reasons = []
    if not head or not frozen:
        rerun_reasons.append("HEAD 或冻结版本缺失，无法证明版本一致")
    elif not frozen_tree or ctree != frozen_tree:
        rerun_reasons.append("当前 code 树与本批冻结版本 code 树"
                             "不同（或冻结对象不可解析）")
    if not git_clean:
        rerun_reasons.append("生成时工作区非 clean（正式基线只接受 "
                             "clean 清单）")
    if not ctree:
        rerun_reasons.append("code 树指纹取不到（git 失败），无法"
                             "证明代码基线")
    import platform
    from datetime import datetime, timezone
    out = {
        "kind": "stitch_eligibility_manifest",
        "generated_by": "code/stitch_eligibility.py",
        "source_manifest": "qa/tiles/manifest.json",
        "frozen_code_version": frozen,
        "frozen_code_tree_sha": frozen_tree,
        "frozen_code_tree_sha_note": "冻结版本 code/ 子树指纹"
                              "（内容寻址对象标识，GPT 第六轮 "
                              "P1-09）：本地冻结 commit 对象存在"
                              "时为 git rev-parse <frozen>:code；"
                              "对象不存在（全新 clone）时取结构化"
                              "映射唯一条目的 code_tree_sha；拼接"
                              "入口以此锚定 manifest code_tree_sha，"
                              "不再要求新机器本地存在冻结 commit。",
        "frozen_commit_remote_sha": frozen_remote,
        "frozen_tree_witness_remote_sha": frozen_witness,
        "frozen_tree_witness_note": "冻结树远程见证提交"
                              "（GPT 第七轮 P2-10）：已核实其 "
                              ":code 树等于 frozen_code_tree_sha；"
                              "拼接入口运行时校验该关系，见证"
                              "对象缺失默认 fail-closed（显式"
                              "降级开关见 config."
                              "ALLOW_UNVERIFIED_REMOTE_MAPPING）。",
        "allow_unverified_remote_mapping": bool(getattr(
            __import__("config"),
            "ALLOW_UNVERIFIED_REMOTE_MAPPING", False)),
        "commit_mapping_rel": __import__("config").COMMIT_MAPPING_REL,
        "commit_mapping_sha256": _map_sha,
        "frozen_tree_object_local": _tree_local,
        "frozen_tree_resolve_error": _frozen_err,
        "code_version_distribution": dict(versions),
        "current_head_sha": head,
        "code_tree_sha": ctree,
        "code_tree_sha_note": "正式基线标识：生成时 HEAD 的 code/ "
                              "子树指纹（git rev-parse HEAD:code）；"
                              "拼接入口实时复核此指纹与当前工作区"
                              "（P1-08），提交 manifest 本身不改变它。",
        "git_clean": git_clean,
        "git_clean_definition": CLEAN_DEFINITION,
        "git_dirty_files": dirty,
        "git_untracked_code_files": untracked_code,
        "git_untracked_count": untracked_n,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(),
        "head_sha_note": "本地 git 提交 SHA；本地历史不进 GitHub，"
                         "与远程 main 提交的对应关系见 "
                         "docs/提交映射表_本地远程.md（2026-12-06 "
                         "各批映射与 blob SHA 对照随本轮同批推仓，"
                         "本轮远程 SHA 推送后回读补记），"
                         "不要求两 SHA 相等。",
        "rerun_required": rerun_required,
        "rerun_reasons": rerun_reasons,
        "rerun_note": "rerun_required=true 时拼接入口整批拒绝：65 块"
                      "扩围拼接前须按 GPT 顺序重跑基线块、在 clean "
                      "工作区重新生成本清单（旧产物不与新代码混跑，"
                      "dirty 清单不作正式基线）。",
        "counts": dict(counts),
        "tiles": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("counts:", dict(counts))
    print("frozen:", frozen, "head:", head,
          "rerun_required:", out["rerun_required"])
    for r in results:
        if r["status"] != "eligible":
            print(r["tile_id"], r["status"], r["reasons"])
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
