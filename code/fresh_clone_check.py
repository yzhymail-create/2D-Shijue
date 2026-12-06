# -*- coding: utf-8 -*-
"""真实 GitHub fresh clone 门禁验证（GPT 第七轮 P2-10）。

在全新临时目录只 clone GitHub main（不复制原开发机 .git
对象），分三件事分别记录，不合并表述：
  A. 冻结锚定单项：冻结 commit 对象应不存在；见证提交
     236aae19… 对象存在且 rev-parse <witness>:code 等于
     冻结树指纹；调 clone 内 stitch_pilot._verify_frozen_
     anchor 记录 detail（推仓前映射无见证字段时走远程
     对象路径，如实记录）。
  B. eligibility 状态：读 clone 内 manifest 的 counts 与
     rerun_required（当前 65 blocked 属预期，不等于识别
     失败）。
  C. 正式 preflight：调 clone 内 preflight_tiles（请求取
     manifest 中任一 tile），预期因 blocked/rerun 拒绝，
     记录拒绝原因（应无锚定失败混入）。
另设 B2 阶段：把本轮本地 code/映射文件 overlay 进 clone
（模拟本轮推仓后的 main），重跑 A 的锚定调用，验证见证
路径 detail（overlay 只改工作区文件，对象库仍为纯 clone）。

用法：PYTHONPATH=<pylibs> python3 code/fresh_clone_check.py
      [--repo-url URL] [--keep]
退出码：A/B/C 任一与预期不符 → 1。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FROZEN = "62f61a1fc45a9176f4cef04e0113e27944ff3282"
FROZEN_TREE = "d224feea46c85ee013b9ff04e2b3140b84a137db"
WITNESS = "236aae1997404af72c575f00bafe193ea912f4d9"
LOCAL_ROOT = Path(__file__).resolve().parent.parent
OVERLAY = ["code/stitch_pilot.py", "code/stitch_eligibility.py",
           "code/config.py", "qa/stitch_pilot/commit_mapping.json"]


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
    args = ap.parse_args()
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

        # ---- A. 冻结锚定单项 ----
        print("\n== A. 冻结锚定单项 ==")
        rc, _ = run(["git", "cat-file", "-t", FROZEN + "^{commit}"],
                    cwd=clone)
        print("冻结 commit 对象存在:", rc == 0, "(预期 False)")
        if rc == 0:
            fails.append("A 冻结对象不应存在")
        rc, wt = run(["git", "rev-parse", WITNESS + ":code"],
                     cwd=clone)
        print("见证 :code 树:", wt.strip(),
              "== 冻结树:", wt.strip() == FROZEN_TREE)
        if wt.strip() != FROZEN_TREE:
            fails.append("A 见证树不等于冻结树")
        sys.path.insert(0, str(clone / "code"))
        import stitch_pilot as sp  # noqa: E402
        ok, det = sp._verify_frozen_anchor(
            clone, FROZEN, FROZEN_TREE)
        print("锚定 (clone 原样):", ok, det)
        if not ok:
            fails.append("A 锚定单项未通过")

        # ---- A2. overlay 本轮文件后重跑锚定（模拟推仓后） ----
        print("\n== A2. overlay 本轮文件后锚定（模拟推仓后 main） ==")
        for rel in OVERLAY:
            shutil.copy2(LOCAL_ROOT / rel, clone / rel)
        for mod in ("stitch_pilot", "stitch_eligibility", "config"):
            sys.modules.pop(mod, None)
        import stitch_pilot as sp2  # noqa: E402
        ok2, det2 = sp2._verify_frozen_anchor(
            clone, FROZEN, FROZEN_TREE)
        print("锚定 (overlay 后):", ok2, det2)
        if not ok2 or "见证锚定" not in det2:
            fails.append("A2 overlay 后未走见证锚定")

        # ---- B. eligibility 状态（只读 manifest） ----
        print("\n== B. eligibility manifest 状态 ==")
        man = json.loads((clone / "qa/stitch_pilot/"
                          "stitch_eligibility_manifest.json")
                         .read_text(encoding="utf-8"))
        print("counts:", man.get("counts"))
        print("rerun_required:", man.get("rerun_required"),
              "git_clean:", man.get("git_clean"))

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
