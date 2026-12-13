# -*- coding: utf-8 -*-
"""OCR 叠加图框去重（R19-33）的单元测试。

只测纯函数（quad_iou / dedup_ocr_boxes），不读图块文件、不跑叠加图生成。
用法：python3 code/test_ocr_overlay_dedup.py（项目根目录运行）
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/home/hatch/workspace/.pylibs")

import make_tile_audit_overlays as gen

N_PASS = 0
FAIL = []


def ok(cond, msg):
    global N_PASS
    if cond:
        N_PASS += 1
        print("PASS", msg)
    else:
        FAIL.append(msg)
        print("FAIL", msg)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def entry(text, b4, conf):
    return {"text": text, "box4": [[float(x), float(y)] for x, y in b4],
            "confidence": conf, "cx": 0.0, "cy": 0.0}


# ---------- quad_iou ----------
ok(abs(gen.quad_iou(box(0, 0, 10, 5), box(0, 0, 10, 5)) - 1.0) < 1e-9,
   "IoU 相同框 = 1")
ok(gen.quad_iou(box(0, 0, 10, 5), box(20, 0, 30, 5)) == 0.0,
   "IoU 不交框 = 0")
# 外 10x10=100，内 4x4=16，相交 16，并 100，IoU 0.16
ok(abs(gen.quad_iou(box(0, 0, 10, 10), box(2, 2, 6, 6)) - 0.16) < 1e-9,
   "IoU 包含框 = 16/100 = 0.16")
# 半重叠：两 10x10 交 5x10=50，并 150，IoU 1/3
ok(abs(gen.quad_iou(box(0, 0, 10, 10), box(5, 0, 15, 10)) - 1.0 / 3.0) < 1e-9,
   "IoU 半重叠 = 1/3")
# 旋转框：与 shapely 2.2.0 在真实 OCR 数据上 531 对（quad_iou>=0.5 的全部对子）
# 逐对核对，最大差 2.4e-13；核对脚本与输出见
# qa/r19-33_quad_iou_crosscheck_20261213/（shapely 仅核对用，未进 requirements）。
# 此处只验旋转后仍判重叠（45 度菱形与正方形交叠，精确值 0.706897，6 位小数）。
rot = [(5, -2), (12, 5), (5, 12), (-2, 5)]
v = gen.quad_iou(box(0, 0, 10, 10), rot)
ok(abs(v - 0.706896551724138) < 1e-9,
   "IoU 旋转框精确值 0.706897（实测 %.15f）" % v)
# 顶点顺时针/逆时针两种写法结果一致（box4 方向不一，须归一化）。
cw = [(0, 0), (0, 10), (10, 10), (10, 0)]
ccw = [(0, 0), (10, 0), (10, 10), (0, 10)]
ok(abs(gen.quad_iou(cw, box(2, 2, 6, 6))
       - gen.quad_iou(ccw, box(2, 2, 6, 6))) < 1e-9,
   "IoU 顺时针/逆时针写法一致")
# 前提：quad_iou 输入须为按序顶点（简单四边形）；顶点顺序错乱/自交四边形
# 不在约定内，结果无定义——此处只验不抛错、结果落在 [0,1] 内，不作正确性断言。
bow = [(0, 0), (10, 10), (10, 0), (0, 10)]
v_bow = gen.quad_iou(bow, box(2, 2, 6, 6))
ok(isinstance(v_bow, float) and 0.0 <= v_bow <= 1.0,
   "前提：自交四边形不抛错、结果在 [0,1] 内（无定义，不作正确性断言）")
# 退化框（面积 0）IoU 为 0，不抛错。
ok(gen.quad_iou([(0, 0), (5, 0), (10, 0), (15, 0)], box(0, 0, 10, 10)) == 0.0,
   "IoU 退化框（共线）= 0")
ok(gen.quad_iou(box(0, 0, 10, 10), [(3, 3), (3, 3), (3, 3), (3, 3)]) == 0.0,
   "IoU 退化框（单点）= 0")

# ---------- dedup_ocr_boxes ----------
# 同处印刷两次读数（IoU>0.5）：只留置信度高的那条。
a = entry("副驾安全气囊开关", box(100, 100, 300, 130), 0.99)
b = entry("副驾安全", box(105, 102, 260, 132), 0.80)
kept, sup = gen.dedup_ocr_boxes([b, a])
ok(len(kept) == 1 and kept[0]["text"] == "副驾安全气囊开关" and sup == 1,
   "去重：重叠读数只留置信度最高")
# 置信度相同：按原顺序，先出现者留（确定性）。
c = entry("X", box(0, 0, 50, 20), 0.9)
d = entry("X2", box(2, 1, 52, 21), 0.9)
kept, sup = gen.dedup_ocr_boxes([c, d])
ok(len(kept) == 1 and kept[0]["text"] == "X" and sup == 1,
   "去重：置信度相同按原顺序留先者")
# 不交的框都留；无 box4 的条目不画框、不计压制。
e = entry("远处", box(1000, 1000, 1100, 1020), 0.9)
kept, sup = gen.dedup_ocr_boxes([a, e, {"text": "坏框", "confidence": 0.9}])
ok(len(kept) == 2 and sup == 0,
   "去重：不交框全留，无 box4 条目不计压制")
# 边界：IoU 恰为 0.5 压制（>= 阈值），略低于 0.5 保留。
# 5x6 两框错开 (1,1)：交 4x5=20，并 40，IoU 恰 0.5；错开 (1.01,1)：IoU 约 0.498。
f = entry("A", box(0, 0, 5, 6), 0.9)
g = entry("B", box(1, 1, 6, 7), 0.8)
ok(abs(gen.quad_iou(f["box4"], g["box4"]) - 0.5) < 1e-12,
   "边界：IoU 恰 0.5")
kept, sup = gen.dedup_ocr_boxes([g, f])
ok(len(kept) == 1 and kept[0]["text"] == "A" and sup == 1,
   "边界：IoU==0.5 压制，只留置信度最高")
h = entry("C", box(1.01, 1, 6.01, 7), 0.8)
ok(gen.quad_iou(f["box4"], h["box4"]) < 0.5,
   "边界：IoU 约 0.498 < 0.5")
kept, sup = gen.dedup_ocr_boxes([h, f])
ok(len(kept) == 2 and sup == 0,
   "边界：IoU<0.5 保留，两框都留")
# 空输入。
kept, sup = gen.dedup_ocr_boxes([])
ok(kept == [] and sup == 0, "去重：空输入返回空")
# 阈值是具名常量 0.5（标准 NMS 值，校准见生成器注释），不是散落魔法数字。
ok(gen.OCR_IOU_DEDUP == 0.5, "去重阈值 OCR_IOU_DEDUP == 0.5")
# 真实数据回归：T_r03_c04 实测 964 条压掉 69 条（与 shapely 探针一致）。
import json
real = json.load(open("qa/tiles/T_r03_c04/ocr_merged.json"))
kept, sup = gen.dedup_ocr_boxes(real)
ok(len(real) == 964 and sup == 69 and len(kept) == 895,
   "去重：T_r03_c04 真实数据 964->895（压 69）")

print("\n%d PASS, %d FAIL" % (N_PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
