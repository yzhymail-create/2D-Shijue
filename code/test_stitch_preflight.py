# -*- coding: utf-8 -*-
"""stitch_pilot 入口 eligibility 门禁测试（GPT 第三轮复审
P1-05，2026-12-06；第四轮复审 P1-06 git_clean 强制 +
P1-07 路径根目录边界，2026-12-06）+ P1-04 生产端
get_code_version 附测。

全部在临时目录构造假 manifest/假 tile 输入，不动真实 qa 数据。
入口级七例（直接调 stitch_pilot.main，证明门禁在真实入口
生效、失败时无部分输出）：
1. 正常 eligible 两块 → main 跑通，输出文件产生；
2. version_mismatch → 拒绝；
3. blocked / incomplete → 拒绝（两子例）；
4. 请求 tile 不在 manifest → 拒绝；
5. manifest 缺失/损坏/空 → 拒绝（三子例）；
6. 输入 JSON 删除/哈希改变（及骨架 PNG 哈希改变）→ 拒绝；
7. 混合请求一不合格 → 整批失败且无部分输出文件。
附加：manifest 重复记录、请求路径与登记不一致、请求重复。

运行：PYTHONPATH=~/workspace/.pylibs python3 code/test_stitch_preflight.py
（项目根目录；stitch_pilot 依赖 cv2/numpy，走 .pylibs）
"""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import stitch_pilot as sp  # noqa: E402

PASS = 0
FAIL = 0
CV = "a" * 40
# 输出名按块数定（GPT 第九轮 P2-02 冷读🟡-2）：合成用例块数见
# build_case（2 块），结果名经 sp.result_filename 唯一口径。
OUTPUT_NAMES = (sp.result_filename(2), "observation_registry.json",
                sp.redraw_filename(2), "stitch_redraw_cz07_crop.png")


def check(name, ok, detail=""):
    global PASS, FAIL
    PASS += bool(ok)
    FAIL += (not ok)
    print(("PASS" if ok else "FAIL"), name, detail)


def sha256_file(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def build_tile(root: Path, tid: str, bbox):
    """在 root 下建一块最小假 tile（JSON+骨架 PNG），返回
    (rel_json, manifest 记录骨架)。bbox 须覆盖 CZ07 裁图中心
    (26778, 547.9)，否则 draw_redraw 裁图为空。"""
    w = root / "qa" / ("work_%s" % tid)
    w.mkdir(parents=True)
    skel = np.zeros((1200, 1200), dtype=np.uint8)
    cv2.line(skel, (100, 600), (1100, 600), 255, 1)
    cv2.line(skel, (600, 600), (600, 900), 255, 1)
    skel_name = "skeleton_final_20261206_090000.png"
    cv2.imwrite(str(w / skel_name), skel)
    d = {
        "run_id": "channel_fix_20261206_090000",
        "code_version": CV,
        "skeleton_final_png": skel_name,
        "channels": [],
        "clip_eyelet_nodes": [],
        "boundary_continuation": {
            "tile_bbox_drawing": bbox,
            "boundary_crossings": [],
        },
    }
    jp = w / "channel_fix_20261206_090000.json"
    jp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    rel = "qa/work_%s/channel_fix_20261206_090000.json" % tid
    rec = {
        "tile_id": tid,
        "source_json": rel,
        "run_id": d["run_id"],
        "code_version": CV,
        "json_sha256": sha256_file(jp),
        "skeleton_png": "qa/work_%s/%s" % (tid, skel_name),
        "skeleton_sha256": sha256_file(w / skel_name),
        "status": "eligible",
        "reasons": [],
    }
    return rel, rec


def build_case(root: Path):
    """两块假 tile + manifest，返回 (requested, manifest_path, out)。"""
    rel1, rec1 = build_tile(root, "T_fake1", [26700, 500, 26850, 650])
    rel2, rec2 = build_tile(root, "T_fake2", [26760, 500, 26910, 650])
    mp = root / "qa" / "stitch_pilot" / "stitch_eligibility_manifest.json"
    mp.parent.mkdir(parents=True)
    # 映射文件（P1-09 完整性钉住：manifest 须登记其哈希）
    map_p = mp.parent / "commit_mapping.json"
    map_p.write_text(json.dumps(
        {"kind": "commit_mapping", "entries": [
            {"local_sha": CV, "remote_sha": None,
             "code_tree_sha": CV}]}, ensure_ascii=False),
        encoding="utf-8")
    man = {"kind": "stitch_eligibility_manifest",
           "frozen_code_version": CV, "rerun_required": False,
           "git_clean": True, "git_dirty_files": [],
           "code_tree_sha": CV, "frozen_code_tree_sha": CV,
           "commit_mapping_rel": "qa/stitch_pilot/commit_mapping.json",
           "commit_mapping_sha256": sha256_file(map_p),
           "tiles": [rec1, rec2]}
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1),
                  encoding="utf-8")
    return [("T_fake1", rel1), ("T_fake2", rel2)], mp, root / "out"


def rewrite_manifest(mp: Path, mutate):
    man = json.loads(mp.read_text(encoding="utf-8"))
    mutate(man)
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1),
                  encoding="utf-8")


def clean_live(root):
    """合成实时工作区状态（P1-08）：与 build_case 的
    code_tree_sha=CV 对齐的 clean 状态。真实 git 端到端
    测试另走真仓库，不用本桩。"""
    return {"head": CV, "code_tree_sha": CV,
            "dirty_tracked": [], "untracked_code": [],
            "error": None}


def run_main(root, requested, mp, out):
    old = sp.ROOT
    sp.ROOT = root
    try:
        with mock.patch.object(sp, "_live_workspace_state",
                               clean_live), \
                mock.patch.object(sp, "_verify_frozen_anchor",
                                  lambda r, f, t: (True, "合成锚定")):
            sp.main(tiles=requested, manifest_path=mp, out_dir=out)
        return None
    except sp.PreflightError as e:
        return e
    finally:
        sp.ROOT = old


def no_outputs(out: Path):
    if not out.exists():
        return True
    return not any((out / n).exists() for n in OUTPUT_NAMES) \
        and not any(out.iterdir())


def expect_reject(name, setup, keyword=None):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        requested = setup(root, requested, mp) or requested
        err = run_main(root, requested, mp, out)
        check(name + " 被拒绝", err is not None,
              ("err=%s" % str(err)[:120]) if err else "未抛 PreflightError")
        if keyword is not None:
            # 区分度断言（自家审查 🟡-1）：拒绝原因须含边界校验
            # 关键词，排除靠其他兜底检查拒绝的假阳性
            check(name + " 拒绝原因含「%s」" % keyword,
                  err is not None and keyword in str(err),
                  ("err=%s" % str(err)[:160]) if err else "未拒绝")
        check(name + " 无部分输出", no_outputs(out),
              "out exists=%s" % out.exists())


def main():
    # 1. 正常 eligible → main 跑通
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        err = run_main(root, requested, mp, out)
        check("1 正常 eligible 通过门禁并跑通", err is None,
              ("err=%s" % err) if err else "")
        check("1 输出文件产生",
              (out / sp.result_filename(len(requested))).is_file()
              and (out / "observation_registry.json").is_file())

    # 2. version_mismatch
    def s2(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            status="version_mismatch",
            reasons=["code_version != 本批冻结版本（合成）"]))
    expect_reject("2 version_mismatch", s2)

    # 3. blocked / incomplete
    def s3a(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][1].update(
            status="blocked", reasons=["合成 blocked"]))
    expect_reject("3a blocked", s3a)

    def s3b(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][1].update(
            status="incomplete", reasons=["合成 incomplete"]))
    expect_reject("3b incomplete", s3b)

    # 4. 请求 tile 不在 manifest
    def s4(root, req, mp):
        return req + [("T_ghost", "qa/work_T_ghost/x.json")]
    expect_reject("4 不在 manifest", s4)

    # 5. manifest 缺失/损坏/空
    def s5a(root, req, mp):
        mp.unlink()
    expect_reject("5a manifest 缺失", s5a)

    def s5b(root, req, mp):
        mp.write_text("{bad json", encoding="utf-8")
    expect_reject("5b manifest 损坏", s5b)

    def s5c(root, req, mp):
        mp.write_text(json.dumps({"tiles": []}), encoding="utf-8")
    expect_reject("5c manifest 空", s5c)

    # 6. 输入删除/哈希改变
    def s6a(root, req, mp):
        (root / req[0][1]).unlink()
    expect_reject("6a 输入 JSON 删除", s6a)

    def s6b(root, req, mp):
        p = root / req[0][1]
        p.write_text(p.read_text(encoding="utf-8") + " ",
                     encoding="utf-8")
    expect_reject("6b 输入 JSON 哈希改变", s6b)

    def s6c(root, req, mp):
        man = json.loads(mp.read_text(encoding="utf-8"))
        sk = root / man["tiles"][0]["skeleton_png"]
        sk.write_bytes(sk.read_bytes() + b"x")
    expect_reject("6c 骨架 PNG 哈希改变", s6c)

    # 7. 混合一不合格 → 整批失败、无部分输出（expect_reject 已查）
    def s7(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][1].update(
            status="blocked", reasons=["合成：混合批中一块不合格"]))
    expect_reject("7 混合一不合格整批失败", s7)

    # 附加：manifest 重复记录 / 路径不一致 / 请求重复
    def s8(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"].append(
            dict(m["tiles"][0])))
    expect_reject("附加 manifest 重复记录", s8)

    def s9(root, req, mp):
        return [(req[0][0], "qa/work_T_fake1/other.json"), req[1]]
    expect_reject("附加 请求路径与登记不一致", s9)

    def s10(root, req, mp):
        return req + [req[0]]
    expect_reject("附加 请求 tile 重复", s10)

    # 自家审查 🟡-1/🟡-2（2026-12-06）：manifest 版本绑定与
    # 骨架登记完整性
    def s11(root, req, mp):
        rewrite_manifest(mp, lambda m: m.update(rerun_required=True))
    expect_reject("审查 rerun_required=true 过期清单", s11)

    def s12(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            code_version="unknown"))
    expect_reject("审查 记录版本 unknown 与 frozen 不一致", s12)

    def s13(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][0].pop(
            "skeleton_png"))
    expect_reject("审查 eligible 缺骨架登记字段", s13)

    def s14(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            skeleton_png=m["tiles"][1]["skeleton_png"],
            skeleton_sha256=m["tiles"][1]["skeleton_sha256"]))
    expect_reject("审查 登记骨架与实际骨架不一致", s14)

    # GPT 第四轮 P1-06：git_clean 强制（HEAD==frozen 但 dirty 拒、
    # 缺字段拒、类型错误拒；git_clean=true 正向已由用例 1 覆盖）
    def s15(root, req, mp):
        rewrite_manifest(mp, lambda m: m.update(
            git_clean=False, git_dirty_files=[" M code/x.py"]))
    expect_reject("P1-06 git_clean=false（版本一致也拒）", s15)

    def s16(root, req, mp):
        rewrite_manifest(mp, lambda m: m.pop("git_clean"))
    expect_reject("P1-06 缺 git_clean 字段", s16)

    def s17(root, req, mp):
        rewrite_manifest(mp, lambda m: m.update(git_clean="true"))
    expect_reject("P1-06 git_clean 类型错误（字符串）", s17)

    def s18(root, req, mp):
        rewrite_manifest(mp, lambda m: m.pop("rerun_required"))
    expect_reject("P1-06 缺 rerun_required 字段", s18)

    # GPT 第四轮 P1-07：路径根目录边界（哈希正确也拒；失败时
    # 输出目录未创建——expect_reject 的 no_outputs 已断言）
    def s19(root, req, mp):
        # JSON 用 ../ 指向根外文件，内容/哈希与登记一致
        outside = root.parent / ("outside_%s.json" % root.name)
        outside.write_bytes((root / req[0][1]).read_bytes())
        rel_out = "../" + outside.name
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            source_json=rel_out))
        return [(req[0][0], rel_out), req[1]]
    expect_reject("P1-07 JSON ../ 穿越（哈希对也拒）", s19,
                  keyword="越界")

    def s20(root, req, mp):
        man = json.loads(mp.read_text(encoding="utf-8"))
        sk_rel = man["tiles"][0]["skeleton_png"]
        outside = root.parent / ("outside_%s.png" % root.name)
        outside.write_bytes((root / sk_rel).read_bytes())
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            skeleton_png="../" + outside.name,
            skeleton_sha256=sha256_file(outside)))
    expect_reject("P1-07 PNG ../ 穿越（哈希对也拒）", s20,
                  keyword="越界")

    def s21(root, req, mp):
        man = json.loads(mp.read_text(encoding="utf-8"))
        sk_rel = man["tiles"][0]["skeleton_png"]
        outside = root.parent / ("outside_link_%s.png" % root.name)
        outside.write_bytes((root / sk_rel).read_bytes())
        link = root / "qa" / "work_T_fake1" / "link_skel.png"
        link.symlink_to(outside)
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            skeleton_png="qa/work_T_fake1/link_skel.png",
            skeleton_sha256=sha256_file(outside)))
    expect_reject("P1-07 根内符号链接指根外", s21, keyword="越界")

    def s22(root, req, mp):
        abs_rel = str((root / req[0][1]).resolve())
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            source_json=abs_rel))
        return [(req[0][0], abs_rel), req[1]]
    expect_reject("P1-07 绝对路径绕过", s22)

    def s23(root, req, mp):
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            source_json=""))
        return [(req[0][0], ""), req[1]]
    expect_reject("P1-07 空路径", s23)

    def s24(root, req, mp):
        # 符号链接循环：resolve 抛错须 fail-closed 而非崩溃放行
        loop = root / "qa" / "work_T_fake1" / "loop.json"
        loop.symlink_to(loop)
        rewrite_manifest(mp, lambda m: m["tiles"][0].update(
            source_json="qa/work_T_fake1/loop.json"))
        return [(req[0][0], "qa/work_T_fake1/loop.json"), req[1]]
    expect_reject("P1-07 符号链接循环", s24)

    # Gimi 双查中严重：git_clean=true 但 untracked_code 非空自相矛盾
    def s25(root, req, mp):
        rewrite_manifest(mp, lambda m: m.update(
            git_untracked_code_files=["code/x.py"]))
    expect_reject("Gimi git_clean 与 untracked_code 矛盾", s25)

    # Gimi 双查低：load_tile 直接调用越界路径须拒（不经 preflight）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        old = sp.ROOT
        sp.ROOT = root
        try:
            try:
                sp.load_tile("T_fake1", "../outside.json",
                             allow_unverified=True)
                check("Gimi load_tile 直接越界拒绝", False, "未抛错")
            except ValueError as e:
                check("Gimi load_tile 直接越界拒绝", True, str(e)[:80])
            try:
                sp.load_tile("T_fake1", requested[0][1])
                check("🟡-4 load_tile 无 expected 默认拒绝",
                      False, "未抛错")
            except ValueError as e:
                check("🟡-4 load_tile 无 expected 默认拒绝",
                      "未验加载" in str(e), str(e)[:80])
            try:
                sp.load_tile("T_fake1", requested[0][1],
                             allow_unverified=True)
                check("Gimi load_tile 正常根内通过", True, "")
            except Exception as e:
                check("Gimi load_tile 正常根内通过", False, str(e)[:80])
        finally:
            sp.ROOT = old

    # 附：P1-04 生产端 get_code_version（run_channel_fix）
    import run_channel_fix as rcf
    sha, err = rcf.get_code_version()
    check("P1-04 生产端真 git 取 SHA",
          err is None and len(sha) == 40
          and all(c in "0123456789abcdef" for c in sha),
          "sha=%s err=%s" % (sha, err))
    with mock.patch.object(rcf.subprocess, "run",
                           side_effect=OSError("no git（合成）")):
        sha2, err2 = rcf.get_code_version()
    check("P1-04 生产端 git 失败置空+记错（不写 unknown）",
          sha2 == "" and bool(err2) and "unknown" not in sha2,
          "sha=%r err=%s" % (sha2, err2))
    fake = mock.Mock(returncode=0, stdout="not-a-sha\n", stderr="")
    with mock.patch.object(rcf.subprocess, "run", return_value=fake):
        sha3, err3 = rcf.get_code_version()
    check("P1-04 生产端 git 输出非 SHA 置空+记错",
          sha3 == "" and bool(err3), "sha=%r err=%s" % (sha3, err3))

    # ---- GPT 第五轮 P1-08：入口实时复核（合成状态直测） ----
    def preflight_with_live(root, requested, mp, live):
        old = sp.ROOT
        sp.ROOT = root
        try:
            with mock.patch.object(sp, "_live_workspace_state",
                                   lambda r: live), \
                    mock.patch.object(sp, "_verify_frozen_anchor",
                                      lambda r, f, t: (True, "合成锚定")):
                return sp.preflight_tiles(requested,
                                          manifest_path=mp,
                                          root=root), None
        except sp.PreflightError as e:
            return None, e
        finally:
            sp.ROOT = old

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        ok, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        check("P1-08 clean 基线 preflight 通过", err is None
              and ok is not None and len(ok) == 2
              and ok[0][2]["tile_id"] == "T_fake1",
              "err=%s" % err)
        bad = clean_live(root)
        bad["dirty_tracked"] = [" M code/stitch_pilot.py"]
        _o, err = preflight_with_live(root, requested, mp, bad)
        check("P1-08 manifest 生成后改 tracked code 拒绝",
              err is not None and "已跟踪改动" in str(err),
              "err=%s" % str(err)[:120])
        bad = clean_live(root)
        bad["untracked_code"] = ["code/evil.py"]
        _o, err = preflight_with_live(root, requested, mp, bad)
        check("P1-08 新增 untracked code 拒绝",
              err is not None and "未跟踪" in str(err),
              "err=%s" % str(err)[:120])
        bad = clean_live(root)
        bad["code_tree_sha"] = "b" * 40
        _o, err = preflight_with_live(root, requested, mp, bad)
        check("P1-08 code 树指纹不一致（HEAD 已变）拒绝",
              err is not None and "树指纹" in str(err),
              "err=%s" % str(err)[:120])
        bad = clean_live(root)
        bad["error"] = "CalledProcessError: git status 失败（合成）"
        _o, err = preflight_with_live(root, requested, mp, bad)
        check("P1-08 git status 失败拒绝（fail-closed）",
              err is not None and "实时 git 复核失败" in str(err),
              "err=%s" % str(err)[:120])
        # manifest 自身被改写不算 dirty（自引用排除，仅此一项）
        man_rel = "qa/stitch_pilot/stitch_eligibility_manifest.json"
        only_man = clean_live(root)
        only_man["dirty_tracked"] = [" M " + man_rel]
        ok, err = preflight_with_live(root, requested, mp, only_man)
        check("P1-08 仅 manifest 自身改动不拒（自引用排除）",
              err is None and ok is not None, "err=%s" % err)
        # manifest 缺 code_tree_sha
        rewrite_manifest(mp, lambda m: m.pop("code_tree_sha"))
        _o, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        check("P1-08 manifest 缺 code_tree_sha 拒绝",
              err is not None and "code_tree_sha" in str(err),
              "err=%s" % str(err)[:120])

    # ---- P1-08 端到端：真 git 仓库 + 真实 main() ----
    import subprocess as _sp
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "code").mkdir()
        (root / "code" / "x.py").write_text("x=1\n", encoding="utf-8")
        def _git(*a):
            _sp.run(["git"] + list(a), cwd=str(root), check=True,
                    capture_output=True, text=True)
        _git("init", "-q")
        _git("config", "user.email", "t@t")
        _git("config", "user.name", "t")
        _git("add", "-A")
        _git("commit", "-qm", "init")
        ctree = _sp.run(["git", "rev-parse", "HEAD:code"],
                        cwd=str(root), check=True,
                        capture_output=True, text=True).stdout.strip()
        head = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                       check=True, capture_output=True,
                       text=True).stdout.strip()
        requested, mp, out = build_case(root)
        def _anchor(m):
            m.update(code_tree_sha=ctree, frozen_code_tree_sha=ctree,
                     frozen_code_version=head)
            for t in m["tiles"]:
                t["code_version"] = head
        rewrite_manifest(mp, _anchor)
        old = sp.ROOT
        sp.ROOT = root
        try:
            ok = sp.preflight_tiles(requested, manifest_path=mp,
                                    root=root)
            check("P1-08 e2e 真仓库 clean preflight 通过",
                  len(ok) == 2, "")
            # 改 tracked code → 真实 main() 拒绝且无输出目录
            (root / "code" / "x.py").write_text("x=2\n",
                                                encoding="utf-8")
            try:
                sp.main(tiles=requested, manifest_path=mp,
                        out_dir=out)
                check("P1-08 e2e 改 tracked code main 拒绝",
                      False, "未抛错")
            except sp.PreflightError as e:
                check("P1-08 e2e 改 tracked code main 拒绝",
                      "已跟踪改动" in str(e), str(e)[:100])
            check("P1-08 e2e 拒绝时输出目录不存在",
                  not out.exists(), "out exists=%s" % out.exists())
            _git("checkout", "--", "code/x.py")
            # 新增 untracked code → 拒绝
            (root / "code" / "y.py").write_text("y=1\n",
                                                encoding="utf-8")
            try:
                sp.main(tiles=requested, manifest_path=mp,
                        out_dir=out)
                check("P1-08 e2e 新增 untracked code 拒绝",
                      False, "未抛错")
            except sp.PreflightError as e:
                check("P1-08 e2e 新增 untracked code 拒绝",
                      "未跟踪" in str(e), str(e)[:100])
            (root / "code" / "y.py").unlink()
            # 提交 code 改动（HEAD 变、树指纹变）→ 拒绝
            (root / "code" / "x.py").write_text("x=3\n",
                                                encoding="utf-8")
            _git("add", "-A")
            _git("commit", "-qm", "change code")
            try:
                sp.main(tiles=requested, manifest_path=mp,
                        out_dir=out)
                check("P1-08 e2e 提交改 code 后指纹不符拒绝",
                      False, "未抛错")
            except sp.PreflightError as e:
                check("P1-08 e2e 提交改 code 后指纹不符拒绝",
                      "树指纹" in str(e), str(e)[:100])
            check("P1-08 e2e 全程无部分输出", no_outputs(out), "")
            # 🟢-3 正例：只提交 manifest（HEAD 前移、code 树
            # 不变）仍通过——P1-08 自引用解法的核心场景
            # （reset 回旧 HEAD 保留工作区文件，再还原 x.py）
            _git("reset", "-q", head)
            _git("checkout", "--", "code/x.py")
            _git("add", "-f", "qa/stitch_pilot/"
                 "stitch_eligibility_manifest.json")
            _git("commit", "-qm", "manifest only")
            ok = sp.preflight_tiles(requested, manifest_path=mp,
                                    root=root)
            check("P1-08 e2e 只提交 manifest 后仍通过",
                  len(ok) == 2, "")
            # 🟡-2 负例：改 manifest 指纹与冻结提交不一致→拒
            rewrite_manifest(mp, lambda m: m.update(
                code_tree_sha="c" * 40))
            try:
                sp.preflight_tiles(requested, manifest_path=mp,
                                   root=root)
                check("🟡-2 指纹未锚定冻结版本拒绝", False, "未抛错")
            except sp.PreflightError as e:
                check("🟡-2 指纹未锚定冻结版本拒绝",
                      "冻结版本" in str(e), str(e)[:100])
        finally:
            sp.ROOT = old

    # 🟢-3：非 git 仓库目录调真实 main() → 拒绝且无输出
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        old = sp.ROOT
        sp.ROOT = root
        try:
            try:
                sp.main(tiles=requested, manifest_path=mp,
                        out_dir=out)
                check("P1-08 非仓库目录 main 拒绝", False, "未抛错")
            except sp.PreflightError as e:
                check("P1-08 非仓库目录 main 拒绝",
                      "实时 git 复核失败" in str(e), str(e)[:100])
            check("P1-08 非仓库拒绝无输出", not out.exists(), "")
        finally:
            sp.ROOT = old

    # ---- symlink 策略：根内 symlink 接受（正例） ----
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        man = json.loads(mp.read_text(encoding="utf-8"))
        sk_rel = man["tiles"][0]["skeleton_png"]
        real = root / sk_rel
        moved = root / "qa" / "work_T_fake1" / "real_skel.png"
        moved.write_bytes(real.read_bytes())
        real.unlink()
        real.symlink_to(moved)
        ok, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        check("symlink 根内链接指根内接受（策略正例）",
              err is None and ok is not None, "err=%s" % err)

    # ---- P2-02：preflight→load 内容竞态 ----
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        ok, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        old = sp.ROOT
        sp.ROOT = root
        try:
            tid, rel, rec = ok[0]
            jp = root / rel
            orig = jp.read_bytes()
            jp.write_bytes(orig + b" ")
            try:
                sp.load_tile(tid, rel, expected=rec)
                check("P2-02 preflight 后改写 JSON load 拒绝",
                      False, "未抛错")
            except ValueError as e:
                check("P2-02 preflight 后改写 JSON load 拒绝",
                      "竞态" in str(e), str(e)[:100])
            jp.write_bytes(orig)
            skp = root / rec["skeleton_png"]
            sk_orig = skp.read_bytes()
            skp.write_bytes(sk_orig + b"x")
            try:
                sp.load_tile(tid, rel, expected=rec)
                check("P2-02 preflight 后改写 PNG load 拒绝",
                      False, "未抛错")
            except ValueError as e:
                check("P2-02 preflight 后改写 PNG load 拒绝",
                      "竞态" in str(e), str(e)[:100])
            skp.write_bytes(sk_orig)
            t = sp.load_tile(tid, rel, expected=rec)
            check("P2-02 内容未变 load 通过",
                  t["tile"] == tid, "")
        finally:
            sp.ROOT = old

    # ---- GPT 第六轮 P1-09：结构化映射解析/唯一性（单元） ----
    import stitch_eligibility as se
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        mp_dir = root / "qa" / "stitch_pilot"
        mp_dir.mkdir(parents=True)
        entries, err = se.load_commit_mapping(root)
        check("P1-09 映射文件缺失 fail-closed",
              entries is None and bool(err), "err=%s" % err)
        fake_frozen = "d" * 40
        fake_tree = "e" * 40
        doc = {"kind": "commit_mapping", "entries": [
            {"local_sha": fake_frozen, "remote_sha": None,
             "code_tree_sha": fake_tree}]}
        (mp_dir / "commit_mapping.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        entries, err = se.load_commit_mapping(root)
        ent, lerr = se.lookup_mapping_entry(entries, fake_frozen)
        check("P1-09 映射唯一条目命中",
              ent is not None and lerr is None
              and ent["code_tree_sha"] == fake_tree,
              "err=%s" % lerr)
        doc["entries"].append(dict(doc["entries"][0]))
        (mp_dir / "commit_mapping.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        entries, err = se.load_commit_mapping(root)
        ent, lerr = (None, err) if err else \
            se.lookup_mapping_entry(entries, fake_frozen)
        check("P1-09 映射重复条目歧义拒绝",
              ent is None and "歧义" in (lerr or ""),
              "err=%s" % lerr)
        ent, lerr = se.lookup_mapping_entry(entries, "f" * 40)
        check("P1-09 映射无条目拒绝",
              ent is None and bool(lerr), "err=%s" % lerr)
        tree, ent2, rerr = se.resolve_frozen_tree(fake_frozen, root)
        check("P1-09 冻结对象缺失时映射解析仍拒歧义",
              tree is None and bool(rerr), "err=%s" % rerr)

    # ---- P1-09 模拟 fresh clone：无冻结 commit 对象真仓库 ----
    # 模拟「只 clone 远程 main、无原机本地对象」：冻结版本
    # 是本地不存在的 40 位 SHA，锚定只能走结构化映射+冻结
    # 树对象（HEAD:code 本身）。真实 GitHub clone 见反馈报告
    # （网络/凭据不可用时以此模拟为准并如实标注）。
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "code").mkdir()
        (root / "code" / "x.py").write_text("x=1\n", encoding="utf-8")
        def _git2(*a):
            _sp.run(["git"] + list(a), cwd=str(root), check=True,
                    capture_output=True, text=True)
        _git2("init", "-q")
        _git2("config", "user.email", "t@t")
        _git2("config", "user.name", "t")
        _git2("add", "-A")
        _git2("commit", "-qm", "init")
        t0 = _sp.run(["git", "rev-parse", "HEAD:code"],
                     cwd=str(root), check=True, capture_output=True,
                     text=True).stdout.strip()
        c_init = _sp.run(["git", "rev-parse", "HEAD"],
                         cwd=str(root), check=True,
                         capture_output=True,
                         text=True).stdout.strip()
        fake_frozen = "d" * 40
        requested, mp, out = build_case(root)
        # P2-10：见证=首提交（其 :code 树即冻结树 t0），
        # 锚定走运行时见证校验（纯映射信任默认拒绝后，
        # remote=None 且无见证不再放行）。
        map_doc = {"kind": "commit_mapping", "entries": [
            {"local_sha": fake_frozen, "remote_sha": None,
             "frozen_tree_witness_remote_sha": c_init,
             "code_tree_sha": t0}]}
        (mp.parent / "commit_mapping.json").write_text(
            json.dumps(map_doc, ensure_ascii=False), encoding="utf-8")
        _git2("add", "-f", "qa/stitch_pilot/commit_mapping.json")
        _git2("commit", "-qm", "mapping")
        def _anchor2(m):
            m.update(code_tree_sha=t0, frozen_code_tree_sha=t0,
                     frozen_code_version=fake_frozen,
                     commit_mapping_sha256=sha256_file(
                         mp.parent / "commit_mapping.json"))
            for t in m["tiles"]:
                t["code_version"] = fake_frozen
        rewrite_manifest(mp, _anchor2)
        old = sp.ROOT
        sp.ROOT = root
        try:
            ok = sp.preflight_tiles(requested, manifest_path=mp,
                                    root=root)
            check("P1-09 fresh clone 同树 preflight 通过",
                  len(ok) == 2, "")
            # 改 code 并提交（树变）→ 拒绝
            (root / "code" / "x.py").write_text("x=2\n",
                                                encoding="utf-8")
            _git2("add", "-A")
            _git2("commit", "-qm", "change code")
            t1 = _sp.run(["git", "rev-parse", "HEAD:code"],
                         cwd=str(root), check=True,
                         capture_output=True,
                         text=True).stdout.strip()
            try:
                sp.preflight_tiles(requested, manifest_path=mp,
                                   root=root)
                check("P1-09 fresh clone 改 code 拒绝（live 复核）",
                      False, "未抛错")
            except sp.PreflightError as e:
                check("P1-09 fresh clone 改 code 拒绝（live 复核）",
                      "树指纹" in str(e), str(e)[:100])
            # 改 code + 改 manifest 双指纹自洽绕过 → 映射拒
            rewrite_manifest(mp, lambda m: m.update(
                code_tree_sha=t1, frozen_code_tree_sha=t1))
            try:
                sp.preflight_tiles(requested, manifest_path=mp,
                                   root=root)
                check("P1-09 改 code+改 manifest 指纹拒绝",
                      False, "未抛错")
            except sp.PreflightError as e:
                check("P1-09 改 code+改 manifest 指纹拒绝",
                      "锚定" in str(e), str(e)[:120])
            # 映射缺失 → 拒绝（还原指纹后删映射）
            rewrite_manifest(mp, lambda m: m.update(
                code_tree_sha=t0, frozen_code_tree_sha=t0))
            _git2("reset", "-q", "HEAD~1")
            _git2("checkout", "--", "code/x.py")
            (mp.parent / "commit_mapping.json").unlink()
            try:
                sp.preflight_tiles(requested, manifest_path=mp,
                                   root=root)
                check("P1-09 映射缺失拒绝", False, "未抛错")
            except sp.PreflightError as e:
                check("P1-09 映射缺失拒绝",
                      "映射" in str(e), str(e)[:120])
        finally:
            sp.ROOT = old

    # ---- 第六轮 §1.3：main 级竞态失败不建输出目录 ----
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        ok, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        old = sp.ROOT
        old_out = sp.OUT
        sp.ROOT = root
        sp.OUT = out
        try:
            jp = root / ok[0][1]
            jp.write_bytes(jp.read_bytes() + b" ")
            try:
                sp._stitch_main(ok)
                check("§1.3 load 竞态失败抛错", False, "未抛错")
            except ValueError as e:
                check("§1.3 load 竞态失败抛错",
                      "竞态" in str(e), str(e)[:100])
            check("§1.3 竞态失败输出目录未创建",
                  not out.exists(), "out exists=%s" % out.exists())
        finally:
            sp.ROOT = old
            sp.OUT = old_out

    # ---- 双查整改 🟡-5：P1-09 四处分支补测 ----
    # (4) manifest 缺 frozen_code_tree_sha 字段
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        rewrite_manifest(mp, lambda m: m.pop("frozen_code_tree_sha"))
        _o, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        check("P1-09 manifest 缺 frozen_code_tree_sha 拒绝",
              err is not None and "frozen_code_tree_sha" in str(err),
              "err=%s" % str(err)[:120])
    # 映射哈希被改（映射文件改动后清单未重建）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        (mp.parent / "commit_mapping.json").write_text(
            '{"kind":"commit_mapping","entries":[]}',
            encoding="utf-8")
        _o, err = preflight_with_live(root, requested, mp,
                                      clean_live(root))
        check("P1-09 映射文件哈希不符拒绝",
              err is not None and "映射文件哈希" in str(err),
              "err=%s" % str(err)[:120])

    # (1)(2)(3) 真仓库锚定分支（live 合成、锚定走真实 git）
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "code").mkdir()
        (root / "code" / "x.py").write_text("x=1\n", encoding="utf-8")
        def _git3(*a):
            _sp.run(["git"] + list(a), cwd=str(root), check=True,
                    capture_output=True, text=True)
        _git3("init", "-q")
        _git3("config", "user.email", "t@t")
        _git3("config", "user.name", "t")
        _git3("add", "-A")
        _git3("commit", "-qm", "c1")
        c1 = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                     check=True, capture_output=True,
                     text=True).stdout.strip()
        t1 = _sp.run(["git", "rev-parse", "HEAD:code"],
                     cwd=str(root), check=True, capture_output=True,
                     text=True).stdout.strip()
        (root / "code" / "x.py").write_text("x=2\n", encoding="utf-8")
        _git3("add", "-A")
        _git3("commit", "-qm", "c2")
        t2 = _sp.run(["git", "rev-parse", "HEAD:code"],
                     cwd=str(root), check=True, capture_output=True,
                     text=True).stdout.strip()
        requested, mp, out = build_case(root)
        def _live_tree(tree):
            return {"head": CV, "code_tree_sha": tree,
                    "dirty_tracked": [], "untracked_code": [],
                    "error": None}
        def _preflight_real_anchor(live):
            old = sp.ROOT
            sp.ROOT = root
            try:
                with mock.patch.object(sp, "_live_workspace_state",
                                       lambda r: live):
                    return sp.preflight_tiles(
                        requested, manifest_path=mp, root=root), None
            except sp.PreflightError as e:
                return None, e
            finally:
                sp.ROOT = old
        # (3) 分支 a：冻结对象存在（c1）但双指纹填 t2 → 锚定拒
        def _a3(m):
            m.update(code_tree_sha=t2, frozen_code_tree_sha=t2,
                     frozen_code_version=c1)
            for t in m["tiles"]:
                t["code_version"] = c1
        rewrite_manifest(mp, _a3)
        _o, err = _preflight_real_anchor(_live_tree(t2))
        check("P1-09 分支a 对象存在但树不符拒绝",
              err is not None and "锚定" in str(err),
              "err=%s" % str(err)[:120])
        # (1) 分支 b：冻结树对象不存在（异仓树）→ 锚定拒
        with tempfile.TemporaryDirectory() as td2:
            r2 = Path(td2)
            (r2 / "code").mkdir()
            (r2 / "code" / "y.py").write_text("y=9\n",
                                              encoding="utf-8")
            _sp.run(["git", "init", "-q"], cwd=str(r2), check=True,
                    capture_output=True)
            _sp.run(["git", "config", "user.email", "t@t"],
                    cwd=str(r2), check=True, capture_output=True)
            _sp.run(["git", "config", "user.name", "t"],
                    cwd=str(r2), check=True, capture_output=True)
            _sp.run(["git", "add", "-A"], cwd=str(r2), check=True,
                    capture_output=True)
            _sp.run(["git", "commit", "-qm", "other"], cwd=str(r2),
                    check=True, capture_output=True)
            t_other = _sp.run(["git", "rev-parse", "HEAD:code"],
                              cwd=str(r2), check=True,
                              capture_output=True,
                              text=True).stdout.strip()
        fake_frozen = "d" * 40
        map_doc = {"kind": "commit_mapping", "entries": [
            {"local_sha": fake_frozen, "remote_sha": None,
             "code_tree_sha": t_other}]}
        (mp.parent / "commit_mapping.json").write_text(
            json.dumps(map_doc, ensure_ascii=False), encoding="utf-8")
        _git3("add", "-f", "qa/stitch_pilot/commit_mapping.json")
        _git3("commit", "-qm", "mapping")
        def _a1(m):
            m.update(code_tree_sha=t_other,
                     frozen_code_tree_sha=t_other,
                     frozen_code_version=fake_frozen,
                     commit_mapping_sha256=sha256_file(
                         mp.parent / "commit_mapping.json"))
            for t in m["tiles"]:
                t["code_version"] = fake_frozen
        rewrite_manifest(mp, _a1)
        _o, err = _preflight_real_anchor(_live_tree(t_other))
        check("P1-09 分支b 冻结树对象不存在拒绝",
              err is not None and "冻结树对象" in str(err),
              "err=%s" % str(err)[:140])
        # (2) 远程对象存在：remote 树对→过；不对→拒
        head_now = _sp.run(["git", "rev-parse", "HEAD"],
                           cwd=str(root), check=True,
                           capture_output=True,
                           text=True).stdout.strip()
        t_head = _sp.run(["git", "rev-parse", "HEAD:code"],
                         cwd=str(root), check=True,
                         capture_output=True,
                         text=True).stdout.strip()
        map_doc["entries"][0].update(
            remote_sha=head_now, remote_code_tree_sha=t_head,
            code_tree_sha=t_head)
        (mp.parent / "commit_mapping.json").write_text(
            json.dumps(map_doc, ensure_ascii=False), encoding="utf-8")
        _git3("add", "-f", "qa/stitch_pilot/commit_mapping.json")
        _git3("commit", "-qm", "mapping remote")
        def _a2(m):
            m.update(code_tree_sha=t_head,
                     frozen_code_tree_sha=t_head,
                     commit_mapping_sha256=sha256_file(
                         mp.parent / "commit_mapping.json"))
        rewrite_manifest(mp, _a2)
        ok, err = _preflight_real_anchor(_live_tree(t_head))
        check("P1-09 远程对象存在且树对通过",
              err is None and ok is not None, "err=%s" % err)
        map_doc["entries"][0]["remote_code_tree_sha"] = t1
        (mp.parent / "commit_mapping.json").write_text(
            json.dumps(map_doc, ensure_ascii=False), encoding="utf-8")
        _git3("add", "-f", "qa/stitch_pilot/commit_mapping.json")
        _git3("commit", "-qm", "mapping remote bad")
        rewrite_manifest(mp, lambda m: m.update(
            commit_mapping_sha256=sha256_file(
                mp.parent / "commit_mapping.json")))
        _o, err = _preflight_real_anchor(_live_tree(t_head))
        check("P1-09 远程对象存在但树不对拒绝",
              err is not None and "远程" in str(err),
              "err=%s" % str(err)[:140])

    # ---- GPT 第七轮 P2-10/P2-11：见证锚定与缺对象策略 ----
    # 真仓库：c1（树 tA）→ c2（树 tB）。冻结=fake（对象
    # 不存在），冻结树=tA。直接调 _verify_frozen_anchor
    # 断言 detail 状态（见证成功/降级/纯映射信任互不混同）。
    import config as _cfg7
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "code").mkdir()
        (root / "code" / "x.py").write_text("x=1\n", encoding="utf-8")
        def _git7(*a):
            _sp.run(["git"] + list(a), cwd=str(root), check=True,
                    capture_output=True, text=True)
        _git7("init", "-q")
        _git7("config", "user.email", "t@t")
        _git7("config", "user.name", "t")
        _git7("add", "-A")
        _git7("commit", "-qm", "c1")
        c1 = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                     check=True, capture_output=True,
                     text=True).stdout.strip()
        tA = _sp.run(["git", "rev-parse", "HEAD:code"],
                     cwd=str(root), check=True, capture_output=True,
                     text=True).stdout.strip()
        (root / "code" / "x.py").write_text("x=2\n", encoding="utf-8")
        _git7("add", "-A")
        _git7("commit", "-qm", "c2")
        c2 = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                     check=True, capture_output=True,
                     text=True).stdout.strip()
        tB = _sp.run(["git", "rev-parse", "HEAD:code"],
                     cwd=str(root), check=True, capture_output=True,
                     text=True).stdout.strip()
        fake_frozen = "d" * 40
        missing_sha = "f" * 40
        mp7 = root / "qa" / "stitch_pilot" / "commit_mapping.json"
        mp7.parent.mkdir(parents=True)
        def _write_map7(ent):
            mp7.write_text(json.dumps(
                {"kind": "commit_mapping", "entries": [ent]},
                ensure_ascii=False), encoding="utf-8")
            _git7("add", "-f", "qa/stitch_pilot/commit_mapping.json")
            _git7("commit", "-qm", "mapping", "--allow-empty")
        def _anchor7(ent, allow=False):
            _write_map7(ent)
            old_allow = _cfg7.ALLOW_UNVERIFIED_REMOTE_MAPPING
            _cfg7.ALLOW_UNVERIFIED_REMOTE_MAPPING = allow
            try:
                return sp._verify_frozen_anchor(root, fake_frozen, tA)
            finally:
                _cfg7.ALLOW_UNVERIFIED_REMOTE_MAPPING = old_allow
        base_ent = {"local_sha": fake_frozen, "remote_sha": None,
                    "code_tree_sha": tA}
        # 见证存在且树等 → 过，状态=见证锚定
        ok, det = _anchor7(dict(base_ent,
                                frozen_tree_witness_remote_sha=c1))
        check("P2-10 见证存在且树等通过",
              ok and "见证锚定" in det, "det=%s" % det)
        # 见证 SHA 错（c2 树 tB≠tA）→ 拒
        ok, det = _anchor7(dict(base_ent,
                                frozen_tree_witness_remote_sha=c2))
        check("P2-10 见证树不符拒绝",
              not ok and "见证" in det, "det=%s" % det)
        # 见证对象缺失 → 默认拒；显式降级 → 过且单独状态
        ok, det = _anchor7(dict(
            base_ent, frozen_tree_witness_remote_sha=missing_sha))
        check("P2-10 见证对象缺失默认拒绝",
              not ok and "见证" in det, "det=%s" % det)
        ok, det = _anchor7(dict(
            base_ent, frozen_tree_witness_remote_sha=missing_sha),
            allow=True)
        check("P2-10 见证缺失显式降级单独状态",
              ok and "未完成远程见证" in det, "det=%s" % det)
        # remote 非空但对象缺失 → 默认拒（不静默跳过）；
        # 显式降级 → 过且记录降级（见证 c1 仍校验）
        ok, det = _anchor7(dict(
            base_ent, remote_sha=missing_sha,
            remote_code_tree_sha=tB,
            frozen_tree_witness_remote_sha=c1))
        check("P2-11 远程对象缺失默认拒绝",
              not ok and "拒绝静默跳过" in det, "det=%s" % det)
        ok, det = _anchor7(dict(
            base_ent, remote_sha=missing_sha,
            remote_code_tree_sha=tB,
            frozen_tree_witness_remote_sha=c1), allow=True)
        check("P2-11 远程缺失显式降级记录",
              ok and "显式降级未校验" in det
              and "见证锚定" in det, "det=%s" % det)
        # remote 存在且批次树对 + 无见证 → 过（远程对象锚定）
        ok, det = _anchor7(dict(base_ent, remote_sha=c2,
                                remote_code_tree_sha=tB))
        check("P2-11 远程存在批次核对通过",
              ok and "远程对象锚定" in det, "det=%s" % det)
        # 纯映射信任（remote/见证均空）→ 默认拒；降级单独状态
        ok, det = _anchor7(dict(base_ent))
        check("P2-11 纯映射信任默认拒绝",
              not ok and "纯映射信任" in det, "det=%s" % det)
        ok, det = _anchor7(dict(base_ent), allow=True)
        check("P2-11 纯映射信任显式降级单独状态",
              ok and det.startswith("纯映射信任路径"),
              "det=%s" % det)
        # shallow clone：冻结树=tB（tip 树，对象在），见证
        # =c1（depth1 缺该对象）→ 见证缺失拒（P2-11）。
        _write_map7({"local_sha": fake_frozen, "remote_sha": None,
                     "code_tree_sha": tB,
                     "frozen_tree_witness_remote_sha": c1})
        with tempfile.TemporaryDirectory() as td_sh:
            sh = Path(td_sh) / "sh"
            _sp.run(["git", "clone", "-q", "--depth", "1",
                     "file://%s" % root, str(sh)], check=True,
                    capture_output=True, text=True)
            shp = sh / "qa" / "stitch_pilot" / "commit_mapping.json"
            if not shp.is_file():
                shp.parent.mkdir(parents=True, exist_ok=True)
                shp.write_text(mp7.read_text(encoding="utf-8"),
                               encoding="utf-8")
                _sp.run(["git", "add", "-f",
                         "qa/stitch_pilot/commit_mapping.json"],
                        cwd=str(sh), capture_output=True)
            ok, det = sp._verify_frozen_anchor(sh, fake_frozen, tB)
            check("P2-11 shallow clone 见证对象缺失拒绝",
                  not ok and "见证" in det, "det=%s" % det)

    print(f"test_stitch_preflight: {PASS}/{PASS + FAIL} PASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
