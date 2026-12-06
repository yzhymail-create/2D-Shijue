# -*- coding: utf-8 -*-
"""fresh_clone_check 锚定值解析测试（GPT 第八轮 P3-01）。

验收：冻结 SHA、冻结树与见证 SHA 从 eligibility manifest
+ commit_mapping 解析；映射/manifest 字段更新后解析结果
自动跟随（不读脚本内旧常量）；不一致/缺失 fail-closed。

运行：python3 code/test_fresh_clone_check.py（项目根目录）
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import fresh_clone_check as fc  # noqa: E402

PASS = 0
FAIL = 0


def check(name, got, want):
    global PASS, FAIL
    ok = got == want
    PASS += ok
    FAIL += (not ok)
    print(("PASS" if ok else "FAIL"), name, "got=", got, "want=", want)


def build(root, frozen, tree, witness, man_witness=None,
          entry_tree=None):
    man = {
        "kind": "stitch_eligibility_manifest",
        "frozen_code_version": frozen,
        "frozen_code_tree_sha": tree,
        "frozen_tree_witness_remote_sha":
            witness if man_witness is None else man_witness,
    }
    mp = root / config.STITCH_ELIGIBILITY_MANIFEST_REL
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(man, ensure_ascii=False),
                  encoding="utf-8")
    doc = {"kind": "commit_mapping", "entries": [
        {"local_sha": frozen, "remote_sha": "d" * 40,
         "code_tree_sha": tree if entry_tree is None else entry_tree,
         "remote_code_tree_sha": "e" * 40,
         "frozen_tree_witness_remote_sha": witness}]}
    cp = root / config.COMMIT_MAPPING_REL
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(doc, ensure_ascii=False),
                  encoding="utf-8")


def expect_error(root):
    try:
        fc.load_anchor_values(root)
    except ValueError:
        return True
    return False


def main():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        build(root, "a" * 40, "b" * 40, "c" * 40)
        got = fc.load_anchor_values(root)
        check("P3-01 从 manifest+映射解析",
              (got["frozen"], got["frozen_tree"], got["witness"]),
              ("a" * 40, "b" * 40, "c" * 40))
        # 字段更新后自动跟随（新冻结版本/新树/新见证）
        build(root, "1" * 40, "2" * 40, "3" * 40)
        got = fc.load_anchor_values(root)
        check("P3-01 映射字段更新后自动跟随",
              (got["frozen"], got["frozen_tree"], got["witness"]),
              ("1" * 40, "2" * 40, "3" * 40))
        check("P3-01 不等于旧硬编码常量",
              got["frozen"] == fc.LEGACY_ANCHOR_ASSERTIONS["frozen"],
              False)
        # manifest 树与映射树不一致 → 拒绝
        build(root, "1" * 40, "2" * 40, "3" * 40,
              entry_tree="9" * 40)
        check("P3-01 manifest/映射冻结树不一致拒绝",
              expect_error(root), True)
        # manifest 见证与映射见证不一致 → 拒绝
        build(root, "1" * 40, "2" * 40, "3" * 40,
              man_witness="8" * 40)
        check("P3-01 manifest/映射见证不一致拒绝",
              expect_error(root), True)
        # 见证缺失 → 拒绝
        build(root, "1" * 40, "2" * 40, "3" * 40,
              man_witness=None)
        docp = root / config.COMMIT_MAPPING_REL
        doc = json.loads(docp.read_text(encoding="utf-8"))
        doc["entries"][0].pop("frozen_tree_witness_remote_sha")
        docp.write_text(json.dumps(doc, ensure_ascii=False),
                        encoding="utf-8")
        manp = root / config.STITCH_ELIGIBILITY_MANIFEST_REL
        man = json.loads(manp.read_text(encoding="utf-8"))
        man.pop("frozen_tree_witness_remote_sha")
        manp.write_text(json.dumps(man, ensure_ascii=False),
                        encoding="utf-8")
        check("P3-01 见证缺失拒绝", expect_error(root), True)
        # 单侧见证缺失拒绝（自家审查 🟡-2：门禁真源是映射，
        # 生成端 manifest 见证从映射抄出，双侧必须同有）
        build(root, "1" * 40, "2" * 40, "3" * 40)
        doc = json.loads(docp.read_text(encoding="utf-8"))
        doc["entries"][0].pop("frozen_tree_witness_remote_sha")
        docp.write_text(json.dumps(doc, ensure_ascii=False),
                        encoding="utf-8")
        check("P3-01 仅 manifest 有见证拒绝（映射侧缺失）",
              expect_error(root), True)
        build(root, "1" * 40, "2" * 40, "3" * 40)
        man = json.loads(manp.read_text(encoding="utf-8"))
        man.pop("frozen_tree_witness_remote_sha")
        manp.write_text(json.dumps(man, ensure_ascii=False),
                        encoding="utf-8")
        check("P3-01 仅映射有见证拒绝（manifest 侧缺失）",
              expect_error(root), True)

    print(f"test_fresh_clone_check: {PASS}/{PASS + FAIL} PASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
