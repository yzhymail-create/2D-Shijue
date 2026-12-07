# -*- coding: utf-8 -*-
"""遮表：只消费 layout.py 的分区结果（需求R23，GPT第五轮复审P0-4）。

第六轮起本模块不再自己猜表格：表格矩形一律来自 layout.json
（整图大表/标题栏 + 排板区内孔位小表），本模块只做坐标映射、
遮罩生成与叠加图。风险区由 layout 给出，未人工确认前下游只许
候选拓扑（需求R23/R41）。
"""
import json

import cv2
import numpy as np

import layout as layout_mod


def load_layout(layout_path):
    """读 layout.json。缺文件直接报错，不回退猜表。"""
    with open(layout_path, "r", encoding="utf-8") as f:
        return json.load(f)


def notes_from_layout(layout, tile_bbox, px_per_unit, shape):
    """技术要求区矩形（GPT 第九轮 P1-02）：功能名绑定按区域排除。"""
    return layout_mod.notes_for_tile(layout, tile_bbox, px_per_unit, shape)


def tables_from_layout(layout, tile_bbox, px_per_unit, shape):
    """layout 表区 → tile 像素矩形。返回 (rects_px, zone_ids)。"""
    return layout_mod.zones_for_tile(layout, tile_bbox, px_per_unit, shape)


def risks_from_layout(layout, tile_bbox, px_per_unit, shape):
    """layout 风险区 → tile 像素矩形（与 tile 相交的部分）。"""
    tx1, ty1, tx2, ty2 = tile_bbox
    out = []
    for r in layout.get("risk_zones", []):
        rx1, ry1, rx2, ry2 = r["bbox_drawing"]
        ix1, iy1 = max(rx1, tx1), max(ry1, ty1)
        ix2, iy2 = min(rx2, tx2), min(ry2, ty2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        out.append({
            "risk_id": r["risk_id"],
            "bbox_px": [int(round((ix1 - tx1) * px_per_unit)),
                        int(round((ty2 - iy2) * px_per_unit)),
                        int(round((ix2 - ix1) * px_per_unit)),
                        int(round((iy2 - iy1) * px_per_unit))],
            "reason": r["reason"],
            "status": r.get("status", "未确认"),
        })
    return out


def make_mask(shape, rects):
    """由表格矩形生成遮罩。uint8：255=遮掉，0=保留（边界零外扩）。"""
    mask = np.zeros(shape, dtype=np.uint8)
    for (x, y, w, h) in rects:
        mask[y:y + h, x:x + w] = 255
    return mask


def save_mask_overlay(gray, mask, rects, out_path, risks=None):
    """遮罩叠加图：原图灰 + 遮罩半透明红 + 矩形框 + 风险框（黄）。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    red = np.zeros_like(vis)
    red[:, :, 2] = 255
    sel = mask > 0
    vis[sel] = (vis[sel] * 0.4 + red[sel] * 0.6).astype(np.uint8)
    for (x, y, w, h) in rects:
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 0, 255), 3)
    for r in risks or []:
        x, y, w, h = r["bbox_px"]
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 200, 255), 3)
    cv2.imwrite(str(out_path), vis)
    return out_path


def detect_tables(gray):
    """已废弃（第六轮）：表格判定改由 layout.py 分区给出。

    旧实现按单阈值在 tile 内猜表（曾误伤连接器外形），GPT 第五轮
    P0-4 要求先分区再识别。调用方须改走 tables_from_layout()。
    """
    raise RuntimeError(
        "zone.detect_tables 已废弃：请先跑 layout 分区（run_layout6.py），"
        "再用 zone.tables_from_layout() 取表区矩形")
