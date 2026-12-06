# -*- coding: utf-8 -*-
"""真实 GitHub fresh clone 门禁验证（GPT 第七轮 P2-10）。

在全新临时目录只 clone GitHub main（不复制原开发机 .git
对象），分三件事分别记录，不合并表述：
  A. 冻结锚定单项：冻结 commit 对象应不存在；见证提交
     （运行时解析）对象存在且 rev-parse <witness>:code
     等于冻结树指纹；调 clone 内 stitch_pilot._verify_
     frozen_anchor 记录 detail（推仓前映射无见证字段时
     走远程对象路径，如实记录）。A 前另从 clone 根解析
     锚定值并与本地解析值三字段比对，不等即 fail
     （自家审查 🟡-1：防本地检出陈旧冒充远程已换版）。
  B. eligibility 状态：读 clone 内 manifest 的 counts 与
     rerun_required（当前 65 blocked 属预期，不等于识别
     失败）。
  C. 正式 preflight：调 clone 内 preflight_tiles（请求取
     manifest 中任一 tile），预期因 blocked/rerun 拒绝，
     记录拒绝原因（应无锚定失败混入）。
另设 A2 阶段：把本地与 clone 内容不同的 code/*.py 与
qa/stitch_pilot/ 映射+manifest 动态 overlay 进 clone
（模拟本轮推仓后的 main；预存未提交 bind3.py/ocr_rot.py
明确排除并在日志注明），重跑 A 的锚定调用，验证见证
路径 detail（overlay 只改工作区文件，对象库仍为纯 clone；
clone 代码调用前清全部项目模块缓存并移除本地 code 的
sys.path 回退，防未来依赖变更静默用旧模块，自家审查
🟡-4）。

GPT 第八轮 P3-01：冻结 SHA、冻结树与见证 SHA 不再写死
在本脚本里，运行时从当前 eligibility manifest 与结构化
commit_mapping 解析（load_anchor_values）；旧常量只保留为
--assert-legacy-anchors 可选断言，默认不参与判定。映射
字段更新后脚本自动跟随，见 code/test_fresh_clone_check.py。

用法：PYTHONPATH=<pylibs> python3 code/fresh_clone_check.py
      [--repo-url URL] [--keep] [--assert-legacy-anchors]
退出码：A/B/C 任一与预期不符 → 1。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import stitch_eligibility as _se  # noqa: E402

# 旧常量只作可选断言（GPT 第八轮 P3-01）：默认不参与判定，
# 运行时锚定值一律从 manifest+commit_mapping 解析，避免
# 冻结版本/见证提交换版后脚本仍验证旧值形成假安全感。
LEGACY_ANCHOR_ASSERTIONS = {
    "frozen": "62f61a1fc45a9176f4cef04e0113e27944ff3282",
    "frozen_tree": "d224feea46c85ee013b9ff04e2b3140b84a137db",
    "witness": "236aae1997404af72c575f00bafe193ea912f4d9",
}
LOCAL_ROOT = Path(__file__).resolve().parent.parent
# A2 overlay 动态生成（自家审查 🟡-4）：本地与 clone 内容
# 不同的 code/*.py + qa/stitch_pilot/ 映射与 manifest；
# 预存未提交改动 bind3.py/ocr_rot.py 不属本轮处置，明确
# 排除（日志注明），不得冒充推仓后 main 的一部分。
OVERLAY_EXCLUDE = {"code/bind3.py", "code/ocr_rot.py"}
PROJECT_MODULES = ("stitch_pilot", "stitch_eligibility", "config",
                   "grouping_utils", "spatial_index",
                   "semantics_q5q11", "skel_utils", "trace_tile",
                   "objects", "zone", "fresh_clone_check")


def _overlay_files(clone):
    rels = []
    cand = sorted((LOCAL_ROOT / "code").glob("*.py"))
    cand += [LOCAL_ROOT / config.COMMIT_MAPPING_REL,
             LOCAL_ROOT / config.STITCH_ELIGIBILITY_MANIFEST_REL]
    for p in cand:
        rel = p.relative_to(LOCAL_ROOT).as_posix()
        if rel in OVERLAY_EXCLUDE:
            continue
        q = clone / rel
        if not q.exists() or q.read_bytes() != p.read_bytes():
            rels.append(rel)
    return rels


def _drop_local_code_path():
    """移除本地 code/ 的 sys.path 回退（自家审查 🟡-4）。

    clone 缺失的模块不得回退加载本地版，否则 A 阶段
    「clone 原样」不成立。锚定值解析已在调用前完成。
    """
    local_code = (LOCAL_ROOT / "code").resolve()
    kept = []
    for p in sys.path:
        try:
            if p and Path(p).resolve() == local_code:
                continue
        except Exception:
            pass
        kept.append(p)
    sys.path[:] = kept


def load_anchor_values(root=None):
    """从 manifest+commit_mapping 解析冻结锚定值（P3-01）。

    返回 dict(frozen, frozen_tree, witness, entry)。任一
    字段缺失/非 40 位、manifest 与映射不一致、映射无唯一
    条目或见证缺失时抛 ValueError（调用方 fail-closed）。
    路径名只在 config.py 一处定义，本函数只引用。
    """
    base = Path(root) if root is not None else LOCAL_ROOT
    man_path = base / config.STITCH_ELIGIBILITY_MANIFEST_REL
    try:
        man = json.loads(man_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise ValueError("eligibility manifest 不可读: %s: %s"
                         % (type(e).__name__, e)) from e
    if not isinstance(man, dict):
        raise ValueError("eligibility manifest 非 dict: %r"
                         % (type(man).__name__,))
    frozen = _se.normalize_sha40(man.get("frozen_code_version"))
    frozen_tree = _se.normalize_sha40(
        man.get("frozen_code_tree_sha"))
    if not frozen or not frozen_tree:
        raise ValueError(
            "manifest frozen_code_version/frozen_code_tree_sha "
            "缺失或非 40 位: %r / %r"
            % (man.get("frozen_code_version"),
               man.get("frozen_code_tree_sha")))
    entries, err = _se.load_commit_mapping(base)
    if err:
        raise ValueError("结构化映射不可用: " + err)
    entry, err = _se.lookup_mapping_entry(entries, frozen)
    if err:
        raise ValueError("结构化映射无唯一冻结条目: " + err)
    entry_tree = _se.normalize_sha40(entry.get("code_tree_sha"))
    if entry_tree != frozen_tree:
        raise ValueError(
            "映射条目 code_tree_sha %r 与 manifest 冻结树 "
            "%r 不一致" % (entry.get("code_tree_sha"), frozen_tree))
    # 见证双侧必须同有且相等（自家审查 🟡-2）：门禁真源是
    # 映射条目见证（stitch_pilot 只读映射），生成端把见证
    # 从映射抄入 manifest；任一侧缺失都属潜伏不一致，
    # 单侧缺失同样 fail-closed，不许 or 兜底放行。
    witness_man = _se.normalize_sha40(
        man.get("frozen_tree_witness_remote_sha"))
    witness_ent = _se.normalize_sha40(
        entry.get("frozen_tree_witness_remote_sha"))
    if not witness_ent:
        raise ValueError("映射条目见证 SHA 缺失（门禁真源，"
                         "frozen_tree_witness_remote_sha）")
    if not witness_man:
        raise ValueError("manifest 见证 SHA 缺失（与映射条目"
                         "不一致，frozen_tree_witness_remote_sha）")
    if witness_man != witness_ent:
        raise ValueError(
            "manifest 见证 %r 与映射见证 %r 不一致"
            % (witness_man, witness_ent))
    witness = witness_ent
    return {"frozen": frozen, "frozen_tree": frozen_tree,
            "witness": witness, "entry": entry}


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True,
                       text=True, timeout=600)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-url",
                    default="https://github.com/yzhymail-create/"
                            "2D-Shijue.git")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--assert-legacy-anchors", action="store_true",
                    help="可选断言：解析值须等于脚本内旧常量"
                         "（默认关，锚定值以 manifest+映射为准）")
    args = ap.parse_args()
    try:
        anchor = load_anchor_values(LOCAL_ROOT)
    except ValueError as e:
        print("锚定值解析失败:", e)
        return 1
    frozen = anchor["frozen"]
    frozen_tree = anchor["frozen_tree"]
    witness = anchor["witness"]
    print("锚定值（manifest+commit_mapping 解析）:")
    print(" frozen:", frozen)
    print(" frozen_tree:", frozen_tree)
    print(" witness:", witness)
    if args.assert_legacy_anchors:
        for _k in ("frozen", "frozen_tree", "witness"):
            if anchor[_k] != LEGACY_ANCHOR_ASSERTIONS[_k]:
                print("可选旧常量断言失败:", _k, anchor[_k],
                      "!=", LEGACY_ANCHOR_ASSERTIONS[_k])
                return 1
        print("可选旧常量断言通过")
    td = tempfile.mkdtemp(prefix="fresh_clone_")
    clone = Path(td) / "clone"
    fails = []
    try:
        rc, out = run(["git", "clone", "-q", args.repo_url,
                       str(clone)])
        print("clone rc=%d" % rc)
        if rc != 0:
            print(out[-500:])
            return 1
        rc, head = run(["git", "rev-parse", "HEAD"], cwd=clone)
        print("clone HEAD:", head.strip())

        # ---- A0. clone 锚定值与本地解析值比对（🟡-1） ----
        print("\n== A0. clone 锚定值比对 ==")
        try:
            clone_anchor = load_anchor_values(clone)
        except ValueError as e:
            print("clone 锚定值解析失败:", e)
            fails.append("A0 clone 锚定值解析失败")
            clone_anchor = None
        if clone_anchor is not None:
            for _k in ("frozen", "frozen_tree", "witness"):
                print(f" {_k}: local={anchor[_k]} "
                      f"clone={clone_anchor[_k]}")
                if clone_anchor[_k] != anchor[_k]:
                    fails.append(f"A0 {_k} 本地与 clone 不一致"
                                 "（检出陈旧或远程已换版）")

        # ---- A. 冻结锚定单项 ----
        print("\n== A. 冻结锚定单项 ==")
        rc, _ = run(["git", "cat-file", "-t", frozen + "^{commit}"],
                    cwd=clone)
        print("冻结 commit 对象存在:", rc == 0, "(预期 False)")
        if rc == 0:
            fails.append("A 冻结对象不应存在")
        rc, wt = run(["git", "rev-parse", witness + ":code"],
                     cwd=clone)
        print("见证 :code 树:", wt.strip(),
              "== 冻结树:", wt.strip() == frozen_tree)
        if wt.strip() != frozen_tree:
            fails.append("A 见证树不等于冻结树")
        sys.path.insert(0, str(clone / "code"))
        _drop_local_code_path()
        # 本脚本顶部已从本地 code 导入 config/stitch_eligibility
        # 解析锚定值；导入 clone 的 stitch_pilot 前清掉全部
        # 项目模块缓存，保证 A 阶段用的是 clone 原样代码与
        # 映射（自家审查 🟡-4：未来依赖变更也不静默用旧模块）。
        for mod in PROJECT_MODULES:
            sys.modules.pop(mod, None)
        import stitch_pilot as sp  # noqa: E402
        ok, det = sp._verify_frozen_anchor(
            clone, frozen, frozen_tree)
        print("锚定 (clone 原样):", ok, det)
        if not ok:
            fails.append("A 锚定单项未通过")

        # ---- A2. overlay 本轮文件后重跑锚定（模拟推仓后） ----
        print("\n== A2. overlay 本轮文件后锚定（模拟推仓后 main） ==")
        overlay = _overlay_files(clone)
        print("overlay 文件（本地与 clone 内容不同，动态生成）:",
              overlay)
        print("overlay 排除（预存未提交，非本轮处置）:",
              sorted(OVERLAY_EXCLUDE))
        for rel in overlay:
            (clone / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(LOCAL_ROOT / rel, clone / rel)
        for mod in PROJECT_MODULES:
            sys.modules.pop(mod, None)
        import stitch_pilot as sp2  # noqa: E402
        ok2, det2 = sp2._verify_frozen_anchor(
            clone, frozen, frozen_tree)
        print("锚定 (overlay 后):", ok2, det2)
        if not ok2 or "见证锚定" not in det2:
            fails.append("A2 overlay 后未走见证锚定")

        # ---- B. eligibility 状态（只读 manifest） ----
        print("\n== B. eligibility manifest 状态 ==")
        man = json.loads((clone / sp2.config.
                          STITCH_ELIGIBILITY_MANIFEST_REL)
                         .read_text(encoding="utf-8"))
        print("counts:", man.get("counts"))
        print("rerun_required:", man.get("rerun_required"),
              "git_clean:", man.get("git_clean"))
        # B 判定（自家审查 🟡-3）：C 的「预期拒绝」前提是
        # 清单未就绪（rerun_required 或存在非 eligible 块）；
        # 前提不成立时 B 必须报警，不许只打印。不断言具体
        # 块数（65 块重跑后口径会变，届时须改本脚本预期）。
        _counts = man.get("counts") or {}
        _nonelig = sum(v for k, v in _counts.items()
                       if k != "eligible" and isinstance(v, int))
        if not _counts:
            fails.append("B manifest counts 为空")
        if man.get("rerun_required") is not True and _nonelig == 0:
            fails.append("B 清单已就绪（rerun_required 非 True "
                         "且无非 eligible 块），与 C 预期拒绝"
                         "前提不符，须更新本脚本预期")

        # ---- C. 正式 preflight（预期拒绝） ----
        print("\n== C. 正式 preflight ==")
        tiles = man.get("tiles") or []
        if tiles:
            t0 = tiles[0]
            req = [(t0["tile_id"], t0.get("source_json"))]
            try:
                sp2.preflight_tiles(req, root=clone)
                print("preflight: 通过（非预期）")
                fails.append("C preflight 不应通过")
            except sp2.PreflightError as e:
                msg = str(e)
                print("preflight: 拒绝（预期）")
                print(msg[:600])
                # 子串与 stitch_pilot preflight 文案「冻结版本
                # 锚定验证失败」钉住对应（自家审查 🟢-3：文案
                # 变更时须同步改此处，否则检查静默失效）。
                if "锚定验证失败" in msg:
                    fails.append("C 拒绝原因含锚定失败")
        else:
            print("manifest 无 tiles，跳过")
            fails.append("C manifest 无 tiles")
    finally:
        if args.keep:
            print("保留:", td)
        else:
            shutil.rmtree(td, ignore_errors=True)
    print("\n结果:", "FAIL " + "; ".join(fails) if fails else "OK")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
