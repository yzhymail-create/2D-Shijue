# -*- coding: utf-8 -*-
"""对象先行隔离（第六轮阶段3，GPT第五轮复审P0-5）：先对象、后路径。

识别顺序（P0-5）：版面分区（layout）→ 对象候选（本模块）→ 屏蔽
连接器外形内部线团/孔位表网格/符号团 → 只在走线路廊内抽骨架
（trace4.trace_corridor）→ 锚点候选连接 → 工程校验。

本模块只吃无字图PNG像素 + layout分区结果 + 表区遮罩，不许import
ezdxf、不读真值（需求R13/R21）。在排板区内先隔离对象：
- 连接器外形轮廓区（connector_outline）：独立墨迹团，面积大、
  填充率高（连接器详图/保险盒面）。其内部像素不进路径追踪。
- 孔位小表区（cavity_table）：layout已给，本模块只登记不重检。
- 卡扣符号区（symbol_cluster）：卡扣详图、接地斜线、引线箭头等
  线外符号团。压在线上的卡扣与路径同属一个连通域，不在此列
  （语义未确认Q9，安全默认不切段，仍走锚点/绑定层处理）。
- ⊙端口候选（port_candidate）：anchors在走廊前景上检出的TERM
  锚点，只登记位置与证据，不遮罩（端口是路径端头，须留在走廊）。
  ⊙圆环可能与连接器外形墨迹相连成同一连通域（tileA IP80实测），
  故遮罩前先在表区前景检TERM，与路径相连者（真端口）设保护盘
  清除盘内对象遮罩；连接器内部假⊙不连路径，照遮。
- 连接器内部件（connector_internal）：bbox完全落在连接器外形
  bbox内的独立小件（如端子排），随连接器一并遮罩。

判法（参数全在config.py OBJ_*，2026-12-02两块实测签名）：
路径网是一个连通域、填充率~0.003~0.005（细线网）；对象是独立
连通域、填充率>0.02。判序路径类优先（低填充或简单弧救援），
防把被表区遮罩切断的路径桩误遮（需求R31：误连优先，误遮路径
造成漏连同样有害）。遮罩按对象实际像素外扩OBJ_MASK_DILATE_PX，
不遮整个bbox（bbox内可能有路径贴边通过，像素遮罩不误伤）；
且外扩永不覆盖路径类连通域的像素（路径像素保护，防贴边咬断）。

走廊 = 全图 - 表区（layout） - 对象内部像素 - 非排板区（layout
formboard区之并集的补集；本两块全在排板区内，补集为空，仍按
规则算并记数）。返回 objects清单 + 走廊遮罩 + 走廊上检出的锚点
（供S4a评价，单一来源不重检）+ 统计。
"""
import cv2
import numpy as np
from skimage.morphology import skeletonize

import anchors as anchors_mod
import config
import layout as layout_mod
import trace_tile

# 对象类别（英文码用于叠加图/JSON，中文名用于报告）
CAT_CONNECTOR = "connector_outline"    # 连接器外形轮廓区
CAT_CONN_INTERNAL = "connector_internal"  # 连接器内部件
CAT_CAVITY = "cavity_table"            # 孔位小表区（layout给）
CAT_SYMBOL = "symbol_cluster"          # 卡扣符号区/符号团
CAT_PORT = "port_candidate"            # ⊙端口候选
CAT_PATH = "path_like"                 # 路径类连通域（留走廊）
CAT_SMALL = "small_fragment"           # 小碎片（留走廊，骨架小域过滤）
CAT_CN = {CAT_CONNECTOR: "连接器外形", CAT_CONN_INTERNAL: "连接器内部件",
          CAT_CAVITY: "孔位小表", CAT_SYMBOL: "卡扣符号/符号团",
          CAT_PORT: "⊙端口候选", CAT_PATH: "路径类", CAT_SMALL: "小碎片"}
CAT_COLOR = {CAT_CONNECTOR: (0, 0, 255), CAT_CONN_INTERNAL: (0, 128, 255),
             CAT_CAVITY: (255, 0, 0), CAT_SYMBOL: (255, 0, 255),
             CAT_PORT: (0, 200, 200), CAT_PATH: (0, 180, 0),
             CAT_SMALL: (255, 180, 0)}
# 启发式置信（非标定概率，只表判法强弱，报告须注明）
CAT_CONF = {CAT_CONNECTOR: 0.9, CAT_CONN_INTERNAL: 0.85,
            CAT_SYMBOL: 0.8, CAT_PORT: 0.7, CAT_PATH: 0.95,
            CAT_SMALL: 0.5}


def _px_rect_to_drawing(tile_bbox, px_per_unit, rect_px):
    """像素矩形 → 图纸坐标矩形 [x1,y1,x2,y2]（y向上，与渲染一致）。"""
    tx1, ty1, tx2, ty2 = tile_bbox
    x, y, w, h = rect_px
    return [round(tx1 + x / px_per_unit, 1), round(ty2 - (y + h) / px_per_unit, 1),
            round(tx1 + (x + w) / px_per_unit, 1), round(ty2 - y / px_per_unit, 1)]


def _component_features(fg, scale):
    """前景连通域特征：面积/bbox/填充率/骨架分支与端点/距离变换最大值。

    骨架只作对象分类证据（连接器线团分支密、路径桩近乎单弧），
    不是路径骨架提取——路径骨架在走廊内由trace4另算（P0-5）。
    返回 (labels, feats列表[按连通域号])。"""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(
        (fg > 0).astype(np.uint8), connectivity=8)
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    jmask = (deg >= 3) & (skel > 0)
    emask = (deg == 1) & (skel > 0)
    dist = cv2.distanceTransform((fg > 0).astype(np.uint8), cv2.DIST_L2, 5)
    feats = [None] * n
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        sel = labels == i
        feats[i] = {
            "comp_id": i, "area_px": area, "bbox_px": [x, y, w, h],
            "fill": round(area / max(w * h, 1), 4),
            "skeleton_junction_px": int((sel & jmask).sum()),
            "skeleton_endpoints": int((sel & emask).sum()),
            "maxdist": round(float(dist[sel].max()) if area else 0.0, 2),
            "skeleton_px": int((sel & (skel > 0)).sum()),
        }
    return labels, feats


def _classify(feat, scale):
    """单连通域分类。判序：路径类（低填充/简单弧）→ 连接器 → 符号 → 小碎片。"""
    s2 = scale * scale
    if feat["fill"] <= config.OBJ_PATH_FILL_MAX:
        return CAT_PATH, "填充率<=%.3f（细线网）" % config.OBJ_PATH_FILL_MAX
    if (feat["skeleton_junction_px"] <= config.OBJ_ARC_JPX_MAX * scale
            and feat["skeleton_endpoints"] <= config.OBJ_ARC_EP_MAX
            and feat["maxdist"] <= config.OBJ_LINE_MAXDIST_MAX * scale):
        return CAT_PATH, "简单弧救援（分支%d/端点%d/半宽%.1f，疑路径桩）" % (
            feat["skeleton_junction_px"], feat["skeleton_endpoints"], feat["maxdist"])
    if feat["area_px"] >= config.OBJ_CONN_MIN_AREA_PX * s2:
        return CAT_CONNECTOR, "面积>=%d且填充率>%.3f（独立墨迹团）" % (
            config.OBJ_CONN_MIN_AREA_PX, config.OBJ_PATH_FILL_MAX)
    if feat["area_px"] >= config.OBJ_MIN_AREA_PX * s2:
        return CAT_SYMBOL, "面积>=%d且非简单弧（符号团）" % config.OBJ_MIN_AREA_PX
    return CAT_SMALL, "面积<%d（留走廊，骨架小域过滤）" % config.OBJ_MIN_AREA_PX


def _formboard_mask(layout, tile_bbox, px_per_unit, shape):
    """非排板区遮罩：layout formboard区并集在tile内的补集。

    无formboard区与tile相交时返回全零并记note（不擅自全遮，
    防layout异常时把整块遮掉；异常由统计暴露）。"""
    tx1, ty1, tx2, ty2 = tile_bbox
    keep = np.zeros(shape, dtype=np.uint8)
    n_hit = 0
    for z in layout.get("zones", []):
        if z["category"] != layout_mod.CAT_FORMBOARD:
            continue
        zx1, zy1, zx2, zy2 = z["bbox_drawing"]
        ix1, iy1 = max(zx1, tx1), max(zy1, ty1)
        ix2, iy2 = min(zx2, tx2), min(zy2, ty2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        n_hit += 1
        px = int(round((ix1 - tx1) * px_per_unit))
        py = int(round((ty2 - iy2) * px_per_unit))
        pw = int(round((ix2 - ix1) * px_per_unit))
        ph = int(round((iy2 - iy1) * px_per_unit))
        keep[py:py + ph, px:px + pw] = 255
    if n_hit == 0:
        return np.zeros(shape, dtype=np.uint8), "无排板区与tile相交，未遮（异常待查）"
    return (keep == 0).astype(np.uint8) * 255, "排板区%d个" % n_hit


def detect_objects(gray_notext, table_mask, layout, tile_bbox, px_per_unit,
                   scale=1.0):
    """对象隔离主入口。

    输入：无字图灰度、表区遮罩（zone.make_mask产物，255=遮）、
    layout分区dict、tile图纸bbox、分辨率。
    返回 (objects, corridor_mask, anchors, stats)：
    - objects: 每对象 {object_id, category, category_cn, bbox_px,
      bbox_drawing, area_px, fill, skeleton_junction_px,
      skeleton_endpoints, maxdist, confidence, evidence, masked,
      zone_id/anchor_id/comp_id}
    - corridor_mask: uint8，255=不进路径追踪（表区+对象内部+非排板区）
    - anchors: 走廊前景上检出的候选锚点（anchors.detect_anchors，
      供S4a一对一评价；⊙端口候选同时登记进objects）
    - stats: 各类计数与走廊像素账
    """
    shape = gray_notext.shape
    fg = trace_tile.binarize(gray_notext, mask=table_mask)
    fg, n_removed = trace_tile.remove_small(
        fg, max(3, int(round(config.MIN_COMPONENT_PX * scale))))
    labels, feats = _component_features(fg, scale)

    # 第一遍分类
    comp_cat = {}
    for f in feats[1:]:
        cat, why = _classify(f, scale)
        comp_cat[f["comp_id"]] = (cat, why)
    # 第二遍：bbox完全落在连接器外形bbox内的非连接器件 → 连接器内部件
    conn_boxes = [f["bbox_px"] for f in feats[1:]
                  if comp_cat[f["comp_id"]][0] == CAT_CONNECTOR]
    for f in feats[1:]:
        cat, why = comp_cat[f["comp_id"]]
        if cat == CAT_CONNECTOR:
            continue
        x, y, w, h = f["bbox_px"]
        for (cx, cy, cw, ch) in conn_boxes:
            if x >= cx and y >= cy and x + w <= cx + cw and y + h <= cy + ch:
                comp_cat[f["comp_id"]] = (
                    CAT_CONN_INTERNAL, "bbox完全在连接器外形bbox内（原判%s）" % cat)
                break

    # 对象像素遮罩（实际像素外扩，不遮bbox）
    obj_mask = np.zeros(shape, dtype=np.uint8)
    masked_cats = (CAT_CONNECTOR, CAT_CONN_INTERNAL, CAT_SYMBOL)
    for f in feats[1:]:
        if comp_cat[f["comp_id"]][0] in masked_cats:
            obj_mask[labels == f["comp_id"]] = 255
    dil = max(1, int(round(config.OBJ_MASK_DILATE_PX * scale)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * dil + 1, 2 * dil + 1))
    obj_mask_dil = cv2.dilate(obj_mask, kernel)
    # 路径像素保护（结构规则）：外扩不得覆盖路径类连通域的像素，
    # 防贴边路径被咬断（2026-12-02实测：tileA N58→IP80竖线贴
    # C02大圆，外扩咬掉6px）。被保护像素数记入统计可复查。
    path_ids = [f["comp_id"] for f in feats[1:]
                if comp_cat[f["comp_id"]][0] == CAT_PATH]
    path_px_mask = np.isin(labels, path_ids) if path_ids else np.zeros(shape, bool)
    n_protected = int((path_px_mask & (obj_mask_dil > 0)).sum())
    obj_mask_dil[path_px_mask] = 0

    # ⊙端口保护盘：表区前景上先检锚点，与路径相连的TERM（真端口）
    # 圆盘内清除对象遮罩。⊙圆环可能与连接器外形墨迹相连成同一
    # 连通域而被整体遮掉（tileA IP80实测：⊙降级为N类洞）；
    # 连接器内部假⊙不连路径，不保护。
    anchors_table, _ = anchors_mod.detect_anchors(
        gray_notext, mask=table_mask, scale=scale)
    port_protect_mask = np.zeros(shape, dtype=np.uint8)
    n_port_protected = 0
    pad = config.OBJ_PORT_PROTECT_PAD_PX * scale
    for a in anchors_table:
        if a["kind"] != "TERM":
            continue
        r = int(round(a["r"] + pad))
        cx, cy = int(round(a["cx"])), int(round(a["cy"]))
        y0, y1 = max(cy - r, 0), min(cy + r + 1, shape[0])
        x0, x1 = max(cx - r, 0), min(cx + r + 1, shape[1])
        yy, xx = np.mgrid[y0:y1, x0:x1]
        disc = (xx - a["cx"]) ** 2 + (yy - a["cy"]) ** 2 <= r * r
        if not (path_px_mask[y0:y1, x0:x1] & disc).any():
            continue  # 不连路径：连接器内部假⊙，不保护
        port_protect_mask[y0:y1, x0:x1][disc] = 255
        n_port_protected += 1
    n_port_px = int(((port_protect_mask > 0) & (obj_mask_dil > 0)).sum())
    obj_mask_dil[port_protect_mask > 0] = 0
    nonform_mask, form_note = _formboard_mask(layout, tile_bbox, px_per_unit, shape)
    corridor_mask = cv2.bitwise_or(cv2.bitwise_or(table_mask, obj_mask_dil),
                                   nonform_mask)

    # 走廊前景上检锚点（单一来源，S4a直接用）；⊙登记为端口候选对象
    anchor_list, anchor_stats = anchors_mod.detect_anchors(
        gray_notext, mask=corridor_mask, scale=scale)

    objects = []
    oid = [0]

    def add(cat, bbox_px, area_px, evidence, masked, conf=None, extra=None):
        oid[0] += 1
        o = {"object_id": "OBJ%03d" % oid[0], "category": cat,
             "category_cn": CAT_CN[cat], "bbox_px": [int(v) for v in bbox_px],
             "bbox_drawing": _px_rect_to_drawing(tile_bbox, px_per_unit, bbox_px),
             "area_px": int(area_px),
             "confidence": conf if conf is not None else CAT_CONF.get(cat, 0.5),
             "evidence": evidence, "masked": bool(masked), "status": "候选"}
        if extra:
            o.update(extra)
        objects.append(o)
        return o

    # 孔位小表（layout给，只登记；像素已在表区遮罩内）
    table_rects, table_ids = layout_mod.zones_for_tile(
        layout, tile_bbox, px_per_unit, shape)
    zone_by_id = {z["zone_id"]: z for z in layout.get("zones", [])}
    for rect, zid in zip(table_rects, table_ids):
        z = zone_by_id.get(zid, {})
        add(CAT_CAVITY, rect, rect[2] * rect[3],
            "layout分区%s（%s）" % (zid, z.get("category_cn", "")),
            masked=True, conf=z.get("confidence"),
            extra={"zone_id": zid, "layout_evidence": z.get("evidence")})

    # 连通域对象（全量登记，含留走廊的路径类/小碎片，供审计）
    for f in feats[1:]:
        cat, why = comp_cat[f["comp_id"]]
        add(cat, f["bbox_px"], f["area_px"], why,
            masked=cat in masked_cats,
            extra={"comp_id": f["comp_id"], "fill": f["fill"],
                   "skeleton_junction_px": f["skeleton_junction_px"],
                   "skeleton_endpoints": f["skeleton_endpoints"],
                   "skeleton_px": f["skeleton_px"], "maxdist": f["maxdist"]})

    # ⊙端口候选（不遮罩；位置依据待Q6确认，状态候选）
    for a in anchor_list:
        if a["kind"] != "TERM":
            continue
        r = a["r"]
        add(CAT_PORT, [a["cx"] - r, a["cy"] - r, 2 * r, 2 * r], a["area"],
            "⊙双圈洞（area=%s circ=%s inner_fg=%s），锚点%s" % (
                a["area"], a["circ"], a["inner_fg"], a["anchor_id"]),
            masked=False,
            extra={"anchor_id": a["anchor_id"], "cx": a["cx"], "cy": a["cy"],
                   "r": r, "position_basis": "暂按测量点⊙（Q6未确认）"})

    counts = {}
    for o in objects:
        counts[o["category"]] = counts.get(o["category"], 0) + 1
    stats = {
        "components_total": len(feats) - 1,
        "removed_small_before": int(n_removed),
        "objects_by_category": counts,
        "objects_masked": sum(1 for o in objects if o["masked"]),
        "table_mask_px": int((table_mask > 0).sum()),
        "object_mask_px": int((obj_mask > 0).sum()),
        "object_mask_dilated_px": int((obj_mask_dil > 0).sum()),
        "path_px_protected_from_dilation": n_protected,
        "port_discs_protected": n_port_protected,
        "port_disc_px_unmasked": n_port_px,
        "anchors_on_table_fg": len(anchors_table),
        "nonformboard_mask_px": int((nonform_mask > 0).sum()),
        "formboard_note": form_note,
        "corridor_mask_px": int((corridor_mask > 0).sum()),
        "corridor_px": int((corridor_mask == 0).sum()),
        "anchor_stats_on_corridor": anchor_stats,
        "params": {k: getattr(config, k) for k in (
            "OBJ_PATH_FILL_MAX", "OBJ_CONN_MIN_AREA_PX", "OBJ_MIN_AREA_PX",
            "OBJ_ARC_JPX_MAX", "OBJ_ARC_EP_MAX", "OBJ_LINE_MAXDIST_MAX",
            "OBJ_MASK_DILATE_PX", "OBJ_PORT_PROTECT_PAD_PX")},
    }
    return objects, corridor_mask, anchor_list, stats


# ---- 单图练习1（2026-12-02 对象定义与方法重整新链第3/4步）----
CAT_CLIP_DETAIL = "clip_detail_zone"     # 卡扣详图区（压线，成区挖内部）
CAT_MARK_RING = "mark_ring"              # 圆圈标记（C1圈/小圈，不触线）
CAT_MARK_ARROW = "mark_arrow"            # 引线箭头（不触线）
CAT_MARK_LEADER = "mark_leader"          # 引线候选（不触线）
CAT_STANDALONE = "standalone_detail"     # 独立符号团/详图候选（不触线）
CAT_CN.update({CAT_CLIP_DETAIL: "卡扣详图区", CAT_MARK_RING: "圆圈标记",
               CAT_MARK_ARROW: "引线箭头", CAT_MARK_LEADER: "引线候选",
               CAT_STANDALONE: "独立符号团/详图候选"})
CAT_COLOR.update({CAT_CLIP_DETAIL: (0, 140, 255), CAT_MARK_RING: (255, 128, 0),
                  CAT_MARK_ARROW: (0, 200, 200), CAT_MARK_LEADER: (200, 200, 0),
                  CAT_STANDALONE: (128, 0, 255)})


def detect_clip_detail_zones(gray_notext, corridor_mask, scale=1.0):
    """卡扣详图成区（新链第3步，对象定义表第5行）：

    压在线上的卡扣详图与路径网同属一个连通域，objects原判法
    （连通域填充率）分不开。本函数在走廊前景上算骨架局部
    分支+端点密度：详图笔画密、分支/端点成团（实测61px窗内
    >=64），路径线/分支点/N圈/IPS方块都低（IPS maxS=25）。
    密度>=CLIP_ZONE_JE_MIN的像素闭运算成区、最小面积过滤。

    返回 (zones, zone_mask, fg, skel)：
    - zones: [{zone_id, bbox_px, area_px, fg_px, junction_px,
      endpoint_px, max_je, entry_exit_px:[[x,y]...]}]
      entry_exit为原骨架穿过区边界的位置（穿线进出点登记，
      供骨架接续画通道，不整框挖断）。
    - zone_mask: uint8，255=区内（已按CLIP_ZONE_DILATE_PX外扩）。
    - fg/skel: 走廊前景与原骨架（与里程碑实验同口径，供对照）。
    只吃像素，不读真值。参数全在config.py（CLIP_ZONE_*）。"""
    fg = trace_tile.binarize(gray_notext, mask=corridor_mask)
    fg, _ = trace_tile.remove_small(
        fg, max(3, int(round(config.MIN_COMPONENT_PX * scale))))
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    jpx = ((deg >= 3) & (skel > 0)).astype(np.float32)
    epx = ((deg == 1) & (skel > 0)).astype(np.float32)
    W = max(3, int(round(config.CLIP_ZONE_WINDOW_PX * scale)))
    S = cv2.boxFilter(jpx + epx, -1, (W, W), normalize=False)
    zone_raw = (S >= config.CLIP_ZONE_JE_MIN * scale).astype(np.uint8)
    ck = max(1, int(round(config.CLIP_ZONE_CLOSE_PX * scale)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ck, ck))
    zone_raw = cv2.morphologyEx(zone_raw, cv2.MORPH_CLOSE, kernel)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(zone_raw, connectivity=8)
    dil = max(1, int(round(config.CLIP_ZONE_DILATE_PX * scale)))
    dkernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dil + 1, 2 * dil + 1))
    min_area = config.CLIP_ZONE_MIN_AREA_PX * scale * scale
    zones = []
    zone_mask = np.zeros(fg.shape, dtype=np.uint8)
    for i in range(1, n):
        sel = lab == i
        area = int(sel.sum())
        if area < min_area:
            continue
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        zone_dil = cv2.dilate(sel.astype(np.uint8), dkernel)
        zone_mask[zone_dil > 0] = 255
        # 穿线进出点：原骨架在区外扩边界带（外扩3px环）内的像素簇质心
        band = cv2.dilate(zone_dil, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (config.CLIP_ZONE_CROSS_KERNEL_PX,
                                config.CLIP_ZONE_CROSS_KERNEL_PX))) & ~zone_dil
        cross = ((skel > 0) & (band > 0)).astype(np.uint8)
        nc, clab, cstats, ccents = cv2.connectedComponentsWithStats(
            cross, connectivity=8)
        pts = [[round(float(ccents[c][0]), 1), round(float(ccents[c][1]), 1)]
               for c in range(1, nc)
               if cstats[c, cv2.CC_STAT_AREA] >= config.CLIP_ZONE_CROSS_MIN_AREA_PX]
        zones.append({
            "zone_id": "CZ%02d" % (len(zones) + 1),
            "category": CAT_CLIP_DETAIL, "category_cn": CAT_CN[CAT_CLIP_DETAIL],
            "bbox_px": [x, y, w, h], "area_px": area,
            "fg_px": int((sel & (fg > 0)).sum()),
            "junction_px": int((sel & (jpx > 0)).sum()),
            "endpoint_px": int((sel & (epx > 0)).sum()),
            "max_je": round(float(S[sel].max()), 1),
            "entry_exit_px": pts, "status": "候选",
            "evidence": "局部(j+e)密度>=%d（窗%dpx），详图笔画成团" % (
                config.CLIP_ZONE_JE_MIN, config.CLIP_ZONE_WINDOW_PX)})
    return zones, zone_mask, fg, skel


def classify_isolated_components(fg, skel, scale=1.0):
    """孤立连通域标记分类（新链第4步登记）：走廊前景中主网之外的
    连通域逐个分类，返回 [{comp_id, category, bbox_px, area_px,
    skeleton_px, junction_px, endpoint_px, maxdist, aspect,
    erase: bool, evidence}]。

    判序（参数config MARK_*，tileA实测签名）：
    - 闭合圆环（j=0/e=0/maxdist<=1.5/bbox<=40）-> 圆圈标记
      （C1圈/小圈），不触线，擦；
    - 实心头（maxdist>=3.5）且长宽比>=2.5 -> 引线箭头，擦；
    - 实心头且长宽比<2.5 -> 独立符号团/详图候选，擦（视图类，
      笔画不进骨架）；
    - 细直孤立段（e=2/j=0/maxdist<=1.5/骨架<=150px）-> 引线
      候选，擦（定义表第17行：引线笔画不进骨架）；
    - 其余 -> 未分类孤立域，只登记不擦（防误擦路径桩）。
    主网（最大连通域）不进本表。压线标记（N/IPS/⊙）在主网内，
    不在此列，只登记不擦（R41）。"""
    deg = trace_tile.neighbor_degree(skel)
    dist = cv2.distanceTransform((fg > 0).astype(np.uint8), cv2.DIST_L2, 5)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(
        (fg > 0).astype(np.uint8), connectivity=8)
    areas = [int(stats[i, cv2.CC_STAT_AREA]) for i in range(n)]
    main_id = int(np.argmax(areas[1:])) + 1 if n > 1 else -1
    out = []
    for i in range(1, n):
        if i == main_id:
            continue
        x, y, w, h = (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
                      int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]))
        sel = lab == i
        sk = sel & (skel > 0)
        jpx = int((sk & (deg >= 3)).sum())
        epx = int((sk & (deg == 1)).sum())
        skpx = int(sk.sum())
        maxdist = round(float(dist[sel].max()), 2)
        aspect = round(max(w, h) / max(min(w, h), 1), 2)
        cat, erase, why = "unclassified_isolated", False, "未命中判据，只登记不擦"
        if (jpx == 0 and epx == 0 and maxdist <= config.MARK_THIN_MAXDIST_MAX * scale
                and max(w, h) <= config.MARK_RING_MAX_BBOX_PX * scale):
            cat, erase = CAT_MARK_RING, True
            why = "闭合圆环（j=0/e=0），不触线"
        elif maxdist >= config.MARK_SOLID_MAXDIST_MIN * scale:
            if aspect >= config.MARK_ARROW_ASPECT_MIN:
                cat, erase = CAT_MARK_ARROW, True
                why = "实心头maxdist=%.1f+长宽比%.1f（引线+箭头）" % (maxdist, aspect)
            else:
                cat, erase = CAT_STANDALONE, True
                why = "实心部maxdist=%.1f、长宽比%.1f（独立符号团/详图）" % (maxdist, aspect)
        elif (epx == 2 and jpx == 0 and maxdist <= config.MARK_THIN_MAXDIST_MAX * scale
                and skpx <= config.MARK_LEADER_SKEL_MAX_PX * scale):
            cat, erase = CAT_MARK_LEADER, True
            why = "细直孤立段（e=2/j=0/骨架%dpx），引线候选" % skpx
        out.append({"comp_id": i, "category": cat,
                    "category_cn": CAT_CN.get(cat, "未分类孤立域"),
                    "bbox_px": [x, y, w, h], "area_px": areas[i],
                    "skeleton_px": skpx, "junction_px": jpx,
                    "endpoint_px": epx, "maxdist": maxdist,
                    "aspect": aspect, "erase": bool(erase),
                    "evidence": why, "status": "候选"})
    return out, main_id, lab  # lab一并返回（审查G-3：调用方不再重算标注）


def draw_objects_overlay(gray, objects, out_png, crop_px=None):
    """对象叠加图：原图灰 + 对象bbox（类别色）+ 对象号/类别码。

    路径类（整块大框）只画框不标号，避免遮挡；crop_px=(x1,y1,x2,y2)
    时出放大图。"""
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for o in objects:
        x, y, w, h = [int(v) for v in o["bbox_px"]]
        col = CAT_COLOR.get(o["category"], (128, 128, 128))
        cv2.rectangle(vis, (x, y), (x + w, y + h), col, 3)
        if o["category"] != CAT_PATH:
            cv2.putText(vis, "%s %s" % (o["object_id"], o["category"]),
                        (x + 4, max(y - 6, 14)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.8, col, 2)
    if crop_px is not None:
        cx1, cy1, cx2, cy2 = crop_px
        vis = vis[cy1:cy2, cx1:cx2]
    cv2.imwrite(str(out_png), vis)
    return out_png
