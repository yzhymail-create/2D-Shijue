# -*- coding: utf-8 -*-
"""OCR认字：只读PNG像素（需求R13/R14）。

复用 visual_tracer/ocr.py 的 RapidOCR 引擎（分块识别+NMS）。
每条结果保存：四点框、AABB、旋转角、置信度、原文（GPT问40）。
认不出不编造，记未识别。中文（Q4 已定 2026-12-06）：渲染字体
修复后中文可认（tileA 实测「组合仪表」「电子助力转向B」等），
功能名提取与绑定口径见 bind.classify / bind2._bind_function_names；
技术要求文字不提取（TECHREQ 只留分类证据）。
"""
import math
import os
import sys
from pathlib import Path

# 路径引导（GPT 完整方案复审 P1-5：清除开发机绝对路径，Windows 可运行）：
# visual_tracer 目录由环境变量 HARNESS_VISUAL_TRACER 指定，缺省为
# 项目上级 visual_tracer；本地依赖目录同理（HARNESS_LOCAL_LIBS，
# 缺省项目上级 .pylibs），目录不存在时不硬插。
# 2026-12-13 R19-10：ocr 引擎改为懒加载（首次调 OCR 时才 import）。
# 原因：本模块以前在顶层 import ocr，任何 import ocr_tile 的模块
# （run_steps5/run_pilot2 等）在没有 visual_tracer 的干净环境
# （CI 新检出、Windows 交付）里连 import 都失败，哪怕调用方根本
# 不用 OCR（门禁/清单类测试只调纯函数）。懒加载后：不用 OCR 的
# 调用方不再被拖累；真正调 OCR 时若引擎缺失，仍按原口径明确报错，
# 不静默降级（报错文案与原来逐字一致）。
_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_vt_dir = Path(os.environ.get(
    "HARNESS_VISUAL_TRACER", str(_PROJECT_ROOT.parent / "visual_tracer")))
if (_vt_dir / "ocr.py").is_file():
    sys.path.insert(0, str(_vt_dir))
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))

_vt_ocr = None


def _get_vt_ocr():
    """首次调 OCR 时才 import visual_tracer/ocr.py（见模块头注释）。"""
    global _vt_ocr
    if _vt_ocr is not None:
        return _vt_ocr
    try:
        import ocr as _ocr  # noqa: E402  visual_tracer OCR（纯像素）
    except ImportError as _e:
        raise ImportError(
            "找不到 visual_tracer/ocr.py：请把 visual_tracer 目录放在"
            "项目上级目录，或设置环境变量 HARNESS_VISUAL_TRACER 指向它"
            "（当前尝试路径：%s）。" % _vt_dir) from _e
    if not hasattr(_ocr, "recognize_tiled"):
        raise ImportError(
            "导入的 ocr 模块缺少 recognize_tiled，不是 visual_tracer 的 "
            "ocr.py（当前路径：%s）；请检查 HARNESS_VISUAL_TRACER。"
            % getattr(_ocr, "__file__", "?"))
    _vt_ocr = _ocr
    return _vt_ocr


def box_angle_deg(box4):
    """由四点框上边方向算文字旋转角（度，-90~90）。"""
    (x1, y1), (x2, y2) = box4[0], box4[1]
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    while ang > 90:
        ang -= 180
    while ang <= -90:
        ang += 180
    return round(ang, 1)


def recognize(gray):
    """整图分块OCR。返回列表[{box4,aabb,angle_deg,text,confidence}]。"""
    raw = _get_vt_ocr().recognize_tiled(gray)
    out = []
    for aabb, text, conf in raw:
        x1, y1, x2, y2 = aabb
        box4 = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        out.append({
            "box4": [[float(a), float(b)] for a, b in box4],
            "aabb": [float(x1), float(y1), float(x2), float(y2)],
            "angle_deg": 0.0,  # 分块接口只给AABB，角度不可得，记0并在报告注明
            "text": text,
            "confidence": float(conf),
            "cx": float((x1 + x2) / 2),
            "cy": float((y1 + y2) / 2),
        })
    return out


def recognize_with_angle(gray):
    """逐块直调引擎以保留四点框与真实角度。返回同recognize()。"""
    engine = _get_vt_ocr().get_engine()
    import cv2
    H, W = gray.shape[:2]
    tile_h, tile_w, overlap = 1500, 1700, 250
    items = []
    for yt in range(0, H, tile_h - overlap):
        for xt in range(0, W, tile_w - overlap):
            tile = gray[yt:min(yt + tile_h, H), xt:min(xt + tile_w, W)]
            img = cv2.cvtColor(tile, cv2.COLOR_GRAY2BGR)
            result, _ = engine(img)
            if not result:
                continue
            for box, text, conf in result:
                gbox = [[float(p[0] + xt), float(p[1] + yt)] for p in box]
                xs = [p[0] for p in gbox]
                ys = [p[1] for p in gbox]
                items.append({
                    "box4": gbox,
                    "aabb": [min(xs), min(ys), max(xs), max(ys)],
                    "angle_deg": box_angle_deg(gbox),
                    "text": text.strip(),
                    "confidence": float(conf),
                    "cx": float(sum(xs) / 4),
                    "cy": float(sum(ys) / 4),
                })
    # NMS去重（IoU>0.4保留高置信）
    items.sort(key=lambda r: -r["confidence"])
    kept = []
    for it in items:
        dup = False
        for k in kept:
            a, b = it["aabb"], k["aabb"]
            ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
            iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            inter = ix * iy
            ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
            if ua > 0 and inter / ua > 0.4:
                dup = True
                break
        if not dup:
            kept.append(it)
    return kept
