# -*- coding: utf-8 -*-
"""分区遮表：只吃PNG像素（需求R23）。

表格特征：等距横竖线密排成矩形。办法：水平线形态学检出行线，
大矩形内行线数达标才判表格，遮其内部（边界零外扩，防擦真路径）。
输出遮罩（uint8，255=遮掉）与遮罩叠加图供人工看。
"""
import cv2
import numpy as np

import config


def detect_tables(gray):
    """检测表格矩形。返回 [(x,y,w,h), ...] 像素坐标。"""
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fg = (bw < 128).astype(np.uint8) * 255
    # 水平线：长横核开运算
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (config.TABLE_HLINE_LEN, 1))
    hlines = cv2.morphologyEx(fg, cv2.MORPH_OPEN, hk)
    # 竖线：长竖核
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, config.TABLE_HLINE_LEN))
    vlines = cv2.morphologyEx(fg, cv2.MORPH_OPEN, vk)
    grid = cv2.bitwise_or(hlines, vlines)
    # 闭运算把网格连成块，找外轮廓
    ck = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    closed = cv2.morphologyEx(grid, cv2.MORPH_CLOSE, ck)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rects = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < config.TABLE_MIN_AREA_PX:
            continue
        # 数矩形内水平线连通域（行数），区分连接器外形
        sub = hlines[y:y + h, x:x + w]
        n, _ = cv2.connectedComponents(sub, connectivity=8)
        if n - 1 >= config.TABLE_MIN_ROWS:
            rects.append((int(x), int(y), int(w), int(h)))
    return rects


def make_mask(shape, rects):
    """由表格矩形生成遮罩。uint8：255=遮掉，0=保留。"""
    mask = np.zeros(shape, dtype=np.uint8)
    for (x, y, w, h) in rects:
        mask[y:y + h, x:x + w] = 255
    return mask


def save_mask_overlay(gray, mask, rects, out_path):
    """遮罩叠加图：原图灰 + 遮罩半透明红 + 矩形框。存PNG。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    red = np.zeros_like(vis)
    red[:, :, 2] = 255
    sel = mask > 0
    vis[sel] = (vis[sel] * 0.4 + red[sel] * 0.6).astype(np.uint8)
    for (x, y, w, h) in rects:
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 0, 255), 3)
    cv2.imwrite(str(out_path), vis)
    return out_path
