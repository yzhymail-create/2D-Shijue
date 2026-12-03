# -*- coding: utf-8 -*-
"""证据图解码（GPT 第三轮 P1-3，2026-12-03）。

docs/evidence/ 下证据图以 .png.b64.txt 入仓（push-files 不收
二进制），本脚本把它们还原为 PNG 并校验：解码后须为 PNG 魔数，
且与同目录已有 .png（若有）逐字节一致；同时自动解析各证据
目录 README.md 的 sha256 表逐图比对，不一致计异常并非零退出
（自家审查 G-4，2026-12-03）。

用法：
  PYTHONPATH=/home/hatch/workspace/.pylibs python3 decode_evidence.py
  （默认扫 docs/evidence/ 全部 .b64.txt，解码写回同目录 .png）
"""
import base64
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
README_NAME_RE = re.compile(r"([A-Za-z0-9_\-]+\.png)")
README_SHA_RE = re.compile(r"\b([0-9a-f]{64})\b")


def readme_hashes(ev):
    """解析各证据目录 README.md 表格中的 文件名→sha256。"""
    table = {}
    for rm in sorted(ev.rglob("README.md")):
        for line in rm.read_text(encoding="utf-8").splitlines():
            m_name = README_NAME_RE.search(line)
            m_sha = README_SHA_RE.search(line)
            if m_name and m_sha:
                table[m_name.group(1)] = m_sha.group(1)
    return table


def main():
    ev = ROOT / "docs" / "evidence"
    files = sorted(ev.rglob("*.png.b64.txt"))
    if not files:
        print("无 .b64.txt 文件")
        return 1
    table = readme_hashes(ev)
    bad = 0
    for f in files:
        data = base64.b64decode(f.read_text(encoding="utf-8"))
        sha = hashlib.sha256(data).hexdigest()
        ok_magic = data.startswith(PNG_MAGIC)
        out = f.with_name(f.name[:-len(".b64.txt")])
        same = ""
        if out.exists():
            same = "与已有PNG一致" if out.read_bytes() == data \
                else "与已有PNG不一致!"
            if out.read_bytes() != data:
                bad += 1
        else:
            out.write_bytes(data)
            same = "已还原"
        if not ok_magic:
            bad += 1
        want = table.get(out.name)
        if want is None:
            readme_note = "README无记录!"
            bad += 1
        elif want != sha:
            readme_note = "与README哈希不一致!"
            bad += 1
        else:
            readme_note = "README哈希一致"
        print("%s sha256=%s %s %s %s" % (
            f.relative_to(ROOT), sha, "PNG" if ok_magic else "非PNG!",
            same, readme_note))
    print("共 %d 图，异常 %d" % (len(files), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
