# -*- coding: utf-8 -*-
"""OCR认字：只读PNG像素（需求R13/R14）。

复用 visual_tracer/ocr.py 的 RapidOCR 引擎（分块识别+NMS）。
每条结果保存：四点框、AABB、旋转角、置信度、原文（GPT问40）。
认不出不编造；中文方框图预计认不出，记未识别。
"""
import math
import sys

sys.path.insert(0, "/home/hatch/workspace/visual_tracer")
sys.path.insert(0, "/home/hatch/workspace/.pylibs")

import ocr as vt_ocr  # noqa: E402  visual_tracer OCR（纯像素）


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
    raw = vt_ocr.recognize_tiled(gray)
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
    engine = vt_ocr.get_engine()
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
