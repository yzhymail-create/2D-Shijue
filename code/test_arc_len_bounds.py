# -*- coding: utf-8 -*-
"""arc_len_from / walk_arc 边界自测（GPT 综合审核 §3.5 整改）。

旧实现访问 skel[q] 前不查边界：端点贴边时 q 为负下标，numpy 负
索引回绕到图像对边，会把对边像素误计入弧长。本自测构造四边/
四角端点用例，验证新实现（code/skel_utils.py）不回绕、不崩、
弧长正确。运行：
  PYTHONPATH=/home/hatch/workspace/.pylibs python3 test_arc_len_bounds.py
全部通过打印 PASS 并以 0 退出；任一失败打印 FAIL 并以 1 退出。
"""
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

import skel_utils
import trace_tile

FAIL = []


def check(name, got, want):
    ok = got == want
    print("%s %s: got=%r want=%r" % ("PASS" if ok else "FAIL", name, got, want))
    if not ok:
        FAIL.append(name)


def make(shape, pixels):
    skel = np.zeros(shape, dtype=np.uint8)
    for (y, x) in pixels:
        skel[y, x] = 255
    deg = trace_tile.neighbor_degree(skel)
    return skel, deg


# 1. 左上角端点：水平弧 6px；对边（右下角）放孤立像素，
#    旧回绕实现会从 (-1,-1) 读到它并误计，新实现不应计。
skel, deg = make((10, 10), [(0, x) for x in range(6)] + [(9, 9)])
check("corner_TL_no_wrap", skel_utils.arc_len_from(skel, deg, (0, 0), 400), 5)

# 2. 右上角端点：水平弧 6px，起点在右上角
skel, deg = make((10, 10), [(0, x) for x in range(4, 10)])
check("corner_TR", skel_utils.arc_len_from(skel, deg, (0, 9), 400), 5)

# 3. 左下角端点：竖直弧 6px，起点在左下角
skel, deg = make((10, 10), [(y, 0) for y in range(4, 10)])
check("corner_BL", skel_utils.arc_len_from(skel, deg, (9, 0), 400), 5)

# 4. 右下角端点：竖直弧 6px，起点在右下角
skel, deg = make((10, 10), [(y, 9) for y in range(4, 10)])
check("corner_BR", skel_utils.arc_len_from(skel, deg, (9, 9), 400), 5)

# 5. 上边中点端点：竖直弧向下 6px
skel, deg = make((10, 10), [(y, 5) for y in range(6)])
check("edge_top", skel_utils.arc_len_from(skel, deg, (0, 5), 400), 5)

# 6. 下边中点端点：竖直弧向上 6px
skel, deg = make((10, 10), [(y, 5) for y in range(4, 10)])
check("edge_bottom", skel_utils.arc_len_from(skel, deg, (9, 5), 400), 5)

# 7. 左边中点端点：水平弧向右 6px
skel, deg = make((10, 10), [(5, x) for x in range(6)])
check("edge_left", skel_utils.arc_len_from(skel, deg, (5, 0), 400), 5)

# 8. 右边中点端点：水平弧向左 6px
skel, deg = make((10, 10), [(5, x) for x in range(4, 10)])
check("edge_right", skel_utils.arc_len_from(skel, deg, (5, 9), 400), 5)

# 9. 越界起点不崩、返回 0
skel, deg = make((10, 10), [(5, 5)])
check("oob_start", skel_utils.arc_len_from(skel, deg, (-1, 5), 400), 0)
check("oob_start2", skel_utils.arc_len_from(skel, deg, (10, 5), 400), 0)

# 10. walk_arc 角点：终点类型与终点位置正确
skel, deg = make((10, 10), [(0, x) for x in range(6)] + [(9, 9)])
n, et, end, path = skel_utils.walk_arc(skel, deg, (0, 0))
check("walk_corner_len", n, 5)
check("walk_corner_end", (et, end), ("endpoint", (0, 5)))

# 11. walk_arc 贴边分支：T 形在上边，起点左端，走至分支点停
# （(0,2) 与 (1,3) 斜邻，8邻域度数已是3，分支簇从 (0,2) 起）
pix = [(0, x) for x in range(7)] + [(1, 3), (2, 3)]
skel, deg = make((10, 10), pix)
n, et, end, path = skel_utils.walk_arc(skel, deg, (0, 0))
check("walk_edge_junction", (et, end), ("junction", (0, 2)))

print("\n%s（%d 项失败）" % ("全部通过" if not FAIL else "有失败", len(FAIL)))
sys.exit(1 if FAIL else 0)
