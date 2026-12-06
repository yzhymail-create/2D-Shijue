# -*- coding: utf-8 -*-
"""stitch_eligibility 门禁负向测试（GPT 第二轮复审 P1-01/P1-02，
2026-12-06；第三轮复审 P1-04 严格 SHA 格式，2026-12-06）。

合成最小 tile 夹具（tmp 目录，不碰真实数据），覆盖：
- 正向：字段齐全、哈希一致、版本两字段一致 → eligible；
- P1-01 四负例：删 geom 文件→blocked、geom_path 改空→
  incomplete、geom_sha256 改空→incomplete、哈希篡改→blocked；
- P1-02 负例：顶层 code_version 与 provenance.
  code_version_full_sha 不一致→blocked；
- 附加：provenance 字段值为空字符串→incomplete；
- P1-04 六例：双 unknown/双短串/双非十六进制/一有效一无效/
  双有效不一致→blocked，双有效一致（大小写规范化）→eligible；
  另 version_error 非空→blocked。

运行：python3 code/test_stitch_eligibility.py（项目根目录）
"""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stitch_eligibility as se  # noqa: E402

CV = "a" * 40
PASS = 0
FAIL = 0


def check(name, got, want):
    global PASS, FAIL
    ok = got == want
    PASS += ok
    FAIL += (not ok)
    print(("PASS" if ok else "FAIL"), name, "got=", got, "want=", want)


def build(root: Path):
    """在 root 下建一块最小 eligible tile，返回 (entry, json_path)。"""
    tile_dir = root / "qa" / "tiles" / "T_test"
    tile_dir.mkdir(parents=True)
    geom = root / "input" / "geom.dxf"
    geom.parent.mkdir(parents=True)
    geom.write_bytes(b"fake-geom-content")
    skel_name = "skeleton_final_20261206_090000.png"
    (tile_dir / skel_name).write_bytes(b"\x89PNG-fake")
    snap = {"CHANNEL_X": 1}
    snap_sha = hashlib.sha256(json.dumps(
        snap, sort_keys=True).encode("utf-8")).hexdigest()
    d = {
        "run_id": "channel_fix_20261206_090000",
        "code_version": CV,
        "config_snapshot": snap,
        "provenance": {
            "code_version_full_sha": CV,
            "input_geom_path": "input/geom.dxf",
            "input_geom_sha256": se.sha256_file(geom),
            "config_snapshot_sha256": snap_sha,
            "config_py_sha256": "d" * 64,
            "exit_code": 0,
            "finished_at": "2026-12-06T09:00:00",
            "outputs": [{"path": "qa/tiles/T_test/" + skel_name,
                         "sha256": hashlib.sha256(
                             b"\x89PNG-fake").hexdigest()}],
        },
        "channels": [],
        "clip_eyelet_nodes": [],
        "skeleton_final_png": skel_name,
        "boundary_continuation": {
            "tile_bbox_drawing": [0, 0, 400, 300],
            "px_to_drawing_transform": {
                "origin_drawing": [0, 300], "px_per_unit": 8,
                "image_size_px": [3200, 2400]},
            "boundary_crossings": [],
            "boundary_near_segments": [],
            "boundary_near_nodes": [],
            "overlap_objects": [],
        },
    }
    jp = tile_dir / "channel_fix.json"
    jp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    entry = {"tile_id": "T_test", "bbox_drawing": [0, 0, 400, 300],
             "stats": {"source_json":
                       "qa/tiles/T_test/channel_fix.json"}}
    return entry, jp, geom


def run_case(mutate=None, delete_geom=False, frozen=CV, root=None):
    if root is not None:
        entry, jp, geom = build(root)
        if mutate:
            d = json.loads(jp.read_text(encoding="utf-8"))
            try:
                mutate(d, root)
            except TypeError:
                mutate(d)
            jp.write_text(json.dumps(d, ensure_ascii=False),
                          encoding="utf-8")
        if delete_geom:
            geom.unlink()
        old = se.ROOT
        se.ROOT = root
        try:
            return se.check_tile(entry, frozen)
        finally:
            se.ROOT = old
    with tempfile.TemporaryDirectory() as td:
        return run_case(mutate, delete_geom, frozen, Path(td))


def main():
    r = run_case()
    check("正向 eligible", r["status"], "eligible")

    r = run_case(delete_geom=True)
    check("P1-01 删 geom 文件", r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(input_geom_path=""))
    check("P1-01 geom_path 改空", r["status"], "incomplete")

    r = run_case(lambda d: d["provenance"].update(input_geom_sha256=""))
    check("P1-01 geom_sha256 改空", r["status"], "incomplete")

    r = run_case(lambda d: d["provenance"].update(
        input_geom_sha256="0" * 64))
    check("P1-01 哈希篡改", r["status"], "blocked")

    r = run_case(lambda d: d.update(code_version="b" * 40))
    check("P1-02 code_version 篡改（与 provenance 不一致）",
          r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(
        code_version_full_sha=""))
    check("附加 provenance 字段值为空", r["status"], "incomplete")

    # 双查整改新增（2026-12-06：自家 🟡-1/🟢 + Gimi REV-01/02/06）
    r = run_case(lambda d: d["provenance"].update(input_geom_path=123))
    check("双查 geom_path 非字符串不崩溃", r["status"], "incomplete")

    r = run_case(lambda d: d["provenance"].update(outputs=["x"]))
    check("双查 outputs 项畸形不崩溃", r["status"], "incomplete")

    r = run_case(lambda d: d.update(code_version=""), frozen=None)
    check("双查 REV-06 顶层 cv 空且 frozen=None 不放行",
          r["status"], "incomplete")

    r = run_case(lambda d, root: d["provenance"].update(
        input_geom_path="input/geom.dxf"))
    check("双查 相对路径存在", r["status"], "eligible")

    r = run_case(lambda d, root: d["provenance"].update(
        input_geom_path=str(root / "input")))
    check("双查 geom 路径为目录", r["status"], "blocked")

    def _outside(d, root):
        outside = root.parent / "outside_geom.dxf"
        outside.write_bytes(b"fake-geom-content")
        d["provenance"]["input_geom_path"] = str(outside)
    r = run_case(_outside)
    check("双查 REV-02 根外路径穿越", r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(
        input_geom_sha256=d["provenance"]["input_geom_sha256"].upper()))
    check("双查 REV-04 大写哈希规范化", r["status"], "eligible")

    r = run_case(delete_geom=True)
    check("双查 负例 reasons 非空", bool(r["reasons"]), True)

    # P1-04 严格 SHA 格式六例（GPT 第三轮复审，2026-12-06）：
    # 字段相等不等于版本身份有效；空=incomplete（上方已覆盖），
    # 非空格式无效=blocked，比较在小写规范化后做。
    def _set_cv(top, prov):
        def f(d):
            d["code_version"] = top
            d["provenance"]["code_version_full_sha"] = prov
        return f

    r = run_case(_set_cv("unknown", "unknown"))
    check("P1-04 双 unknown", r["status"], "blocked")

    r = run_case(_set_cv("abc123", "abc123"))
    check("P1-04 双短串", r["status"], "blocked")

    r = run_case(_set_cv("g" * 40, "g" * 40))
    check("P1-04 双非十六进制（40 位含 g）", r["status"], "blocked")

    r = run_case(_set_cv(CV, "unknown"))
    check("P1-04 一有效一无效", r["status"], "blocked")

    r = run_case(_set_cv("b" * 40, "c" * 40))
    check("P1-04 双有效不一致", r["status"], "blocked")

    r = run_case(_set_cv("A" * 40, "a" * 40))
    check("P1-04 双有效一致（大小写规范化）", r["status"], "eligible")

    r = run_case(lambda d: d["provenance"].update(
        version_error="git rev-parse HEAD 失败（合成）"))
    check("P1-04 version_error 非空", r["status"], "blocked")

    # Gimi 补审高严重 a/b（2026-12-06）：路径越界与崩溃产物
    r = run_case(lambda d: d["provenance"].update(exit_code=1))
    check("Gimi exit_code 非 0（崩溃产物）", r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(exit_code=None))
    check("Gimi exit_code 缺失（未正常结束）", r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(outputs=[]))
    check("Gimi outputs 为空", r["status"], "incomplete")

    r = run_case(lambda d: d["provenance"].update(
        outputs=[{"path": "../outside.png", "sha256": "e" * 64}]))
    check("Gimi outputs 路径越界", r["status"], "blocked")

    r = run_case(lambda d: d.update(
        skeleton_final_png="../skeleton_final_20261206_090000.png"))
    check("Gimi 骨架名带路径越界", r["status"], "blocked")

    r = run_case(lambda d: d["provenance"].update(
        config_py_sha256="not-hex"))
    check("Gimi config_py_sha256 格式无效", r["status"], "incomplete")

    # GPT 第四轮 P1-06：clean 口径分类与 rerun 强制
    dirty, ucode, un = se.classify_porcelain(
        [" M code/bind3.py", " D code/old.py", "?? qa/work_x/a.json",
         "?? output/b.xlsx"])
    check("P1-06 已跟踪改动判 dirty", len(dirty), 2)
    check("P1-06 产物未跟踪只计数", (ucode, un), ([], 2))
    dirty2, ucode2, un2 = se.classify_porcelain(
        ["?? code/new_module.py", "?? qa/work_x/a.json"])
    check("P1-06 code/ 未跟踪判 dirty 类", ucode2,
          ["code/new_module.py"])
    check("P1-06 HEAD==frozen 且 clean 无需重跑",
          se.compute_rerun_required(CV, CV, True), False)
    check("P1-06 HEAD==frozen 但 dirty 须重跑",
          se.compute_rerun_required(CV, CV, False), True)
    check("P1-06 HEAD!=frozen 须重跑",
          se.compute_rerun_required("b" * 40, CV, True), True)
    check("P1-06 HEAD 缺失须重跑（fail-closed）",
          se.compute_rerun_required(None, CV, True), True)
    check("P1-06 frozen 缺失须重跑（fail-closed）",
          se.compute_rerun_required(CV, None, True), True)
    check("P1-06 git_clean 类型错误须重跑",
          se.compute_rerun_required(CV, CV, "true"), True)
    # P1-08 树指纹口径（自家审查 🟡-3）：HEAD 前移但 code
    # 树一致 → 无需重跑；树不同/指纹缺失 → 须重跑
    check("P1-08 HEAD 前移但 code 树一致无需重跑",
          se.compute_rerun_required("b" * 40, CV, True,
                                    "c" * 40, "c" * 40), False)
    check("P1-08 code 树不一致须重跑",
          se.compute_rerun_required(CV, CV, True,
                                    "c" * 40, "d" * 40), True)
    check("P1-08 冻结树指纹缺失须重跑（fail-closed）",
          se.compute_rerun_required(CV, CV, True, "c" * 40, None),
          True)
    # Gimi 双查高严重：git status 非零退出不得静默判 clean
    import subprocess as _sp
    from unittest import mock as _mock
    with _mock.patch.object(
            se.subprocess, "run",
            side_effect=_sp.CalledProcessError(128, "git status")):
        _d, _u, _n = se.git_status_porcelain()
    check("Gimi git status 失败判 dirty（fail-closed）",
          (_d, _n), (["<git status 失败>"], -1))

    # P2-01（GPT 第五轮）：绝对路径拒绝 + 项目根整体迁移复现
    r = run_case(lambda d, root: d["provenance"].update(
        input_geom_path=str(root / "input" / "geom.dxf")))
    check("P2-01 input_geom_path 绝对路径拒绝", r["status"],
          "blocked")
    import shutil
    with tempfile.TemporaryDirectory() as td:
        root_a = Path(td) / "proj_a"
        entry, jp, geom = build(root_a)
        root_b = Path(td) / "elsewhere" / "proj_b"
        shutil.copytree(root_a, root_b)
        old = se.ROOT
        se.ROOT = root_b
        try:
            r = se.check_tile(entry, CV)
        finally:
            se.ROOT = old
        check("P2-01 项目根整体迁移后仍可校验",
              r["status"], "eligible")

    # P1-09（GPT 第六轮）：冻结树指纹两级解析
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        fake_frozen = "d" * 40
        fake_tree = "e" * 40
        tree, ent, err = se.resolve_frozen_tree(fake_frozen, root)
        check("P1-09 对象+映射都缺失解析失败",
              (tree, bool(err)), (None, True))
        mp_dir = root / "qa" / "stitch_pilot"
        mp_dir.mkdir(parents=True)
        doc = {"kind": "commit_mapping", "entries": [
            {"local_sha": fake_frozen, "remote_sha": "f" * 40,
             "code_tree_sha": fake_tree}]}
        (mp_dir / "commit_mapping.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        tree, ent, err = se.resolve_frozen_tree(fake_frozen, root)
        check("P1-09 对象缺失走映射唯一条目",
              (tree, err), (fake_tree, None))
        check("P1-09 映射条目带远程 SHA",
              ent.get("remote_sha") if ent else None, "f" * 40)
        doc["entries"][0]["code_tree_sha"] = "not-a-sha"
        (mp_dir / "commit_mapping.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        tree, ent, err = se.resolve_frozen_tree(fake_frozen, root)
        check("P1-09 映射条目树指纹畸形拒绝",
              (tree, bool(err)), (None, True))

    print(f"test_stitch_eligibility: {PASS}/{PASS + FAIL} PASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
