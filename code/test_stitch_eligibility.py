# -*- coding: utf-8 -*-
"""stitch_eligibility 门禁负向测试（GPT 第二轮复审 P1-01/P1-02，
2026-12-06）。

合成最小 tile 夹具（tmp 目录，不碰真实数据），覆盖：
- 正向：字段齐全、哈希一致、版本两字段一致 → eligible；
- P1-01 四负例：删 geom 文件→blocked、geom_path 改空→
  incomplete、geom_sha256 改空→incomplete、哈希篡改→blocked；
- P1-02 负例：顶层 code_version 与 provenance.
  code_version_full_sha 不一致→blocked；
- 附加：provenance 字段值为空字符串→incomplete。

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
    skel_name = "skel_20261206_090000.png"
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
            "input_geom_path": str(geom),
            "input_geom_sha256": se.sha256_file(geom),
            "config_snapshot_sha256": snap_sha,
            "outputs": [],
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

    print(f"test_stitch_eligibility: {PASS}/{PASS + FAIL} PASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
