# -*- coding: utf-8 -*-
"""stitch_pilot 入口 eligibility 门禁测试（GPT 第三轮复审
P1-05，2026-12-06）+ P1-04 生产端 get_code_version 附测。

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
OUTPUT_NAMES = ("stitch_result.json", "observation_registry.json",
                "stitch_redraw.png", "stitch_redraw_cz07_crop.png")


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
    man = {"kind": "stitch_eligibility_manifest",
           "frozen_code_version": CV, "rerun_required": False,
           "tiles": [rec1, rec2]}
    mp = root / "qa" / "stitch_pilot" / "stitch_eligibility_manifest.json"
    mp.parent.mkdir(parents=True)
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1),
                  encoding="utf-8")
    return [("T_fake1", rel1), ("T_fake2", rel2)], mp, root / "out"


def rewrite_manifest(mp: Path, mutate):
    man = json.loads(mp.read_text(encoding="utf-8"))
    mutate(man)
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1),
                  encoding="utf-8")


def run_main(root, requested, mp, out):
    old = sp.ROOT
    sp.ROOT = root
    try:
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


def expect_reject(name, setup):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        requested, mp, out = build_case(root)
        requested = setup(root, requested, mp) or requested
        err = run_main(root, requested, mp, out)
        check(name + " 被拒绝", err is not None,
              ("err=%s" % str(err)[:120]) if err else "未抛 PreflightError")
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
              (out / "stitch_result.json").is_file()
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

    print(f"test_stitch_preflight: {PASS}/{PASS + FAIL} PASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
