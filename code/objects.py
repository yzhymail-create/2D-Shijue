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
  （Q9已定2026-12-05：卡扣是分段点，切段在锚点/绑定/拼接层处理，
  本模块只成区挖内部笔画，不切段）。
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
import skel_utils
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
        # 弧段统计（长线救援判据，2026-12-03）：本连通域骨架按
        # 特殊点分弧，记最长弧/前二弧和/前二弧是否共线。在 bbox
        # 裁剪内算（pad=2 防度数在裁边失真；连通域骨架邻居都在
        # 本域内，裁剪不改弧长）。
        arc1 = arc2sum = 0
        collinear = False
        sub_sel = sel & (skel > 0)
        if sub_sel.any():
            pad = 2
            cx0, cy0 = max(x - pad, 0), max(y - pad, 0)
            cx1 = min(x + w + pad, skel.shape[1])
            cy1 = min(y + h + pad, skel.shape[0])
            sub = (sub_sel[cy0:cy1, cx0:cx1]).astype(np.uint8) * 255
            dsub = trace_tile.neighbor_degree(sub)
            _am, arcs = skel_utils.build_arc_table(sub, dsub)
            ranked = sorted(arcs.values(), key=lambda a: -a["length"])
            if ranked:
                arc1 = int(ranked[0]["length"])
                arc2sum = int(sum(a["length"] for a in ranked[:2]))
                if len(ranked) >= 2:
                    collinear = _arcs_collinear(ranked[0], ranked[1], scale)
        feats[i] = {
            "comp_id": i, "area_px": area, "bbox_px": [x, y, w, h],
            "fill": round(area / max(w * h, 1), 4),
            "skeleton_junction_px": int((sel & jmask).sum()),
            "skeleton_endpoints": int((sel & emask).sum()),
            "maxdist": round(float(dist[sel].max()) if area else 0.0, 2),
            "skeleton_px": int((sel & (skel > 0)).sum()),
            "longest_arc_px": arc1,
            "top2_arc_px": arc2sum,
            "top2_collinear": bool(collinear),
        }
    return labels, feats


def _arcs_collinear(a1, a2, scale):
    """两弧是否共线接续：a2 两端点到 a1 弦线（首末像素连线）的
    距离都 <= OBJ_LINE_RESCUE_COLLINEAR_PX。表格边框的前二长弧是
    平行双边（相距数十px），不共线；被压线符号劈成两段的同一条
    路径线，两段同线。a1 弦长过短（近环）不判共线。"""
    p = a1["pixels"]
    if len(p) < 2 or len(a2["pixels"]) < 2:
        return False
    (y0, x0), (y1, x1) = p[0], p[-1]
    chord = float(np.hypot(x1 - x0, y1 - y0))
    if chord < 50 * scale:
        return False
    tol = config.OBJ_LINE_RESCUE_COLLINEAR_PX * scale
    for (qy, qx) in (a2["pixels"][0], a2["pixels"][-1]):
        d = abs((x1 - x0) * (y0 - qy) - (x0 - qx) * (y1 - y0)) / chord
        if d > tol:
            return False
    return True


def _classify(feat, scale):
    """单连通域分类。判序：路径类（低填充）→ 闭合圆环 → 简单弧救援
    → 长线救援 → 连接器 → 符号 → 小碎片。"""
    s2 = scale * scale
    if feat["fill"] <= config.OBJ_PATH_FILL_MAX:
        return CAT_PATH, "填充率<=%.3f（细线网）" % config.OBJ_PATH_FILL_MAX
    # 闭合圆环（2026-12-03 T_r02_c05误描修复）：无分支无端点的整环
    # 不是路径桩（路径段必有端点或分支），是视图内圆/标记圆；
    # 此前被简单弧救援误判路径类进走廊描红（实测双圆视图左圆
    # 59x58）。小环（<=MARK_RING_MAX_BBOX_PX，N圈/C1圈量级）不在
    # 此列：留走廊供锚点检出，孤立域擦除层按圆环标记处理。
    if (feat["skeleton_junction_px"] == 0 and feat["skeleton_endpoints"] == 0
            and max(feat["bbox_px"][2], feat["bbox_px"][3])
            > config.MARK_RING_MAX_BBOX_PX * scale):
        return CAT_SYMBOL, "闭合圆环（j=0/e=0/bbox>%d，视图内圆或标记圆，非路径）" % (
            config.MARK_RING_MAX_BBOX_PX)
    if (feat["skeleton_junction_px"] <= config.OBJ_ARC_JPX_MAX * scale
            and feat["skeleton_endpoints"] <= config.OBJ_ARC_EP_MAX
            and feat["maxdist"] <= config.OBJ_LINE_MAXDIST_MAX * scale):
        return CAT_PATH, "简单弧救援（分支%d/端点%d/半宽%.1f，疑路径桩）" % (
            feat["skeleton_junction_px"], feat["skeleton_endpoints"], feat["maxdist"])
    # 长线救援（2026-12-03 T_r02_c05漏描修复）：路径线压着卡扣/符号
    # 时线+符号同属一个连通域，填充率被抬过路径上限、分支数超
    # 简单弧上限，整线被误判连接器/符号团遮掉。骨架若有主导长弧
    # （单弧贯通 bbox，或前二弧共线接续——被符号劈成两段的同一
    # 条线），判路径类留走廊，符号笔画交卡扣成区/通道恢复处理。
    # 表格边框前二长弧是平行双边不共线，连接器视图填充/长宽比
    # 先拦（五块实测签名见 config OBJ_LINE_RESCUE_*）。
    bw_, bh_ = feat["bbox_px"][2], feat["bbox_px"][3]
    aspect = max(bw_, bh_) / max(min(bw_, bh_), 1)
    if (feat["fill"] <= config.OBJ_LINE_RESCUE_FILL_MAX
            and aspect >= config.OBJ_LINE_RESCUE_ASPECT_MIN
            and feat["skeleton_endpoints"] >= 1
            and feat.get("longest_arc_px", 0)
            >= config.OBJ_LINE_RESCUE_ARC1_MIN_PX * scale
            and (feat["longest_arc_px"] >= config.OBJ_LINE_RESCUE_SPAN_RATIO
                 * max(bw_, bh_)
                 or (feat.get("top2_collinear")
                     and feat.get("top2_arc_px", 0)
                     >= config.OBJ_LINE_RESCUE_TOP2_RATIO * max(bw_, bh_)))):
        return CAT_PATH, ("长线救援（填充%.3f/长宽比%.1f/最长弧%dpx/"
                          "前二弧%dpx共线=%s，线+压线符号）" % (
                              feat["fill"], aspect, feat["longest_arc_px"],
                              feat["top2_arc_px"], feat["top2_collinear"]))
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
    # 表格墨迹补全（2026-12-03 T_r03_c05 表格边框误描修复）：layout
    # 表区矩形可能比表格墨迹小一圈（实测 Z009 底边差 40px、左边
    # 差 7px），露在矩形外的边框/底行格线残存成一个低填充连通
    # 域，被误判路径类（细线网）进走廊描红。原始前景连通域若多
    # 数像素落在表区矩形内，整域并入表区遮罩（表格格线本是一
    # 个连通域；路径线不穿表区，不会被整域并入）。
    fg_raw = trace_tile.binarize(gray_notext)
    fg_raw, _ = trace_tile.remove_small(
        fg_raw, max(3, int(round(config.MIN_COMPONENT_PX * scale))))
    table_mask = table_mask.copy()
    n_tab_complete = 0
    n_tab_complete_px = 0
    if (table_mask > 0).any():
        nlab, lab_raw = cv2.connectedComponents(
            (fg_raw > 0).astype(np.uint8), connectivity=8)
        in_tab = table_mask > 0
        for i in range(1, nlab):
            sel = lab_raw == i
            tot = int(sel.sum())
            inside = int((sel & in_tab).sum())
            if inside > 0 and inside / tot >= config.TABLE_INK_COMPLETE_RATIO:
                n_tab_complete_px += int((sel & ~in_tab).sum())
                table_mask[sel] = 255
                n_tab_complete += 1
    fg = fg_raw.copy()
    fg[table_mask > 0] = 0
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
                   "skeleton_px": f["skeleton_px"], "maxdist": f["maxdist"],
                   "longest_arc_px": f["longest_arc_px"],
                   "top2_arc_px": f["top2_arc_px"],
                   "top2_collinear": f["top2_collinear"]})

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
        "table_ink_completed_components": int(n_tab_complete),
        "table_ink_completed_px": int(n_tab_complete_px),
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
            "OBJ_LINE_RESCUE_FILL_MAX", "OBJ_LINE_RESCUE_ASPECT_MIN",
            "OBJ_LINE_RESCUE_ARC1_MIN_PX", "OBJ_LINE_RESCUE_SPAN_RATIO",
            "OBJ_LINE_RESCUE_TOP2_RATIO", "OBJ_LINE_RESCUE_COLLINEAR_PX",
            "OBJ_MASK_DILATE_PX", "OBJ_PORT_PROTECT_PAD_PX",
            "TABLE_INK_COMPLETE_RATIO")},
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


CAT_CLIP_NODE = "clip_eyelet_node"  # 卡扣中心小圆（眼圈）节点候选
CAT_CN.update({CAT_CLIP_NODE: "卡扣中心小圆节点候选"})
CAT_COLOR.update({CAT_CLIP_NODE: (255, 0, 0)})


def _ring_kernel(r, half):
    """圆环核：距中心 [r-half, r+half] 的像素为1。"""
    R = int(np.ceil(r + half)) + 1
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    d = np.hypot(xx, yy)
    return ((d >= r - half) & (d <= r + half)).astype(np.float32)


def _eyelet_touch_components(fgf, cx, cy, r, scale):
    """环外触碰检验：圆心 (cx,cy) 半径 r 的环带 [r+a, r+b] 内前景
    连通域数（面积>=下限）。路径线穿眼圈时环带内有进/出线笔画；
    孤立 C1 圈环带内无笔画（与 anchors 触碰判据同理）。"""
    a = config.CLIP_EYELET_TOUCH_ANNULUS_PX[0] * scale
    b = config.CLIP_EYELET_TOUCH_ANNULUS_PX[1] * scale
    R = int(np.ceil(r + b)) + 1
    y0, y1 = max(cy - R, 0), min(cy + R + 1, fgf.shape[0])
    x0, x1 = max(cx - R, 0), min(cx + R + 1, fgf.shape[1])
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - cx, yy - cy)
    ann = ((fgf[y0:y1, x0:x1] > 0) & (d >= r + a) & (d <= r + b)).astype(np.uint8)
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(ann, connectivity=8)
    min_area = config.CLIP_EYELET_TOUCH_MIN_AREA_PX * scale * scale
    return sum(1 for i in range(1, n)
               if stats[i, cv2.CC_STAT_AREA] >= min_area)


def detect_clip_eyelet_nodes(fg, zones, tile_bbox, px_per_unit, scale=1.0):
    """卡扣中心小圆（眼圈）节点候选（单图练习2，用户2026-12-02定：
    有定位的卡扣，中心小圆就是节点，要提取出来；边界线全挖不描）。

    判法：路径线从眼圈圆心穿过，圆内背景洞被线劈成两半，anchors
    的洞判法失效；改用圆环核相关匹配环笔画——对每个半径r建环核与
    走廊前景相关，覆盖率（环上前景像素占比）峰值即圆心。只在卡扣
    详图区 bbox 外扩 CLIP_EYELET_SEARCH_MARGIN_PX 内找峰值（眼圈可
    位于区边缘外）。每半径取多个峰值（抑制后），按覆盖率降序逐个
    验环外触碰（线穿眼圈的证据，防邻近 C1 圈抢峰）；覆盖率 >=
    CLIP_EYELET_COV_MIN 且触碰域数 >= CLIP_EYELET_TOUCH_MIN_COMP
    才产出候选，每区至多一个（一个卡扣详图一个眼圈）。

    输入：fg=走廊前景（detect_clip_detail_zones 返回的同口径 fg，
    挖区之前）、zones=卡扣详图区清单、tile 图纸 bbox、分辨率。
    输出：(nodes, best_by_zone)。nodes=[{node_id, zone_id, cx, cy
    （像素）, x, y（图纸坐标）, r_px, coverage, touch_components,
    status='候选', evidence}]；best_by_zone={zone_id: 该区搜索范围
    内环覆盖率最大值}，无候选区也回写（如 CZ07=0.25），供产物
    JSON 核阈值论证（审查 Y-1）。
    语义门控（Q9 已定 2026-12-05：卡扣是分段点）：眼圈候选只进
    候选拓扑，切段在拼接层，正式拓扑仍人工转换（R41/R34）。
    只吃像素，不读真值。参数全在 config.py（CLIP_EYELET_*）。"""
    tx1, ty1, tx2, ty2 = tile_bbox
    fgf = (fg > 0).astype(np.float32)
    H, W = fgf.shape
    r_lo = max(3, int(round(config.CLIP_EYELET_R_MIN_PX * scale)))
    r_hi = max(r_lo, int(round(config.CLIP_EYELET_R_MAX_PX * scale)))
    half = config.CLIP_EYELET_RING_HALF_PX * scale
    margin = int(round(config.CLIP_EYELET_SEARCH_MARGIN_PX * scale))
    pad = int(round(config.CLIP_EYELET_CROP_PAD_PX * scale))
    kernels = [(r, _ring_kernel(r, half)) for r in range(r_lo, r_hi + 1)]
    nodes = []
    best_by_zone = {}
    for z in zones:
        bx, by, bw, bh = z["bbox_px"]
        x0, y0 = max(bx - pad, 0), max(by - pad, 0)
        x1, y1 = min(bx + bw + pad, W), min(by + bh + pad, H)
        crop = fgf[y0:y1, x0:x1]
        # 峰值搜索范围：区 bbox 外扩 margin（裁剪坐标）
        sx0, sy0 = max(bx - margin - x0, 0), max(by - margin - y0, 0)
        sx1 = min(bx + bw + margin - x0, crop.shape[1])
        sy1 = min(by + bh + margin - y0, crop.shape[0])
        peaks = []  # (coverage, r, cx, cy) 全图坐标
        zone_best = 0.0  # 该区最高环覆盖率（无候选也回写，审查Y-1）
        for r, k in kernels:
            cov = cv2.filter2D(crop, -1, k) / max(float(k.sum()), 1.0)
            sub = cov[sy0:sy1, sx0:sx1].copy()
            if sub.size == 0:  # 区bbox完全落在裁剪外，防argmax空数组抛错
                continue
            zone_best = max(zone_best, float(sub.max()))
            for _ in range(config.CLIP_EYELET_PEAKS_PER_R):
                idx = int(np.argmax(sub))
                py, px = np.unravel_index(idx, sub.shape)
                c = float(sub[py, px])
                if c < config.CLIP_EYELET_COV_MIN:
                    break
                peaks.append((c, r, int(px + sx0 + x0), int(py + sy0 + y0)))
                # 抑制该峰值邻域（半径 r 圆盘），取下一个峰值
                yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
                sub[np.hypot(xx - px, yy - py) <= r] = 0.0
        best_by_zone[z["zone_id"]] = round(zone_best, 3)
        peaks.sort(key=lambda p: -p[0])
        chosen = None
        for c, r, cx, cy in peaks:
            touch = _eyelet_touch_components(fgf, cx, cy, r, scale)
            if touch >= config.CLIP_EYELET_TOUCH_MIN_COMP:
                chosen = (c, r, cx, cy, touch)
                break
        if chosen is None:
            continue
        cov_best, r_best, cx, cy, touch = chosen
        nodes.append({
            "node_id": "CLN%02d" % (len(nodes) + 1),
            "category": CAT_CLIP_NODE, "category_cn": CAT_CN[CAT_CLIP_NODE],
            "zone_id": z["zone_id"],
            "cx": cx, "cy": cy,
            "x": round(tx1 + cx / px_per_unit, 1),
            "y": round(ty2 - cy / px_per_unit, 1),
            "r_px": int(r_best), "coverage": round(cov_best, 3),
            "touch_components": int(touch),
            "status": "候选",
            "evidence": "环核相关覆盖率%.2f（r=%dpx）+环外触碰%d域，区%s" % (
                cov_best, r_best, touch, z["zone_id"])})
    # 去重：两候选圆心过近视为同一圆，留覆盖率高者（防相邻区重复检）
    dedupe = config.CLIP_EYELET_DEDUPE_PX * scale
    nodes.sort(key=lambda nd: -nd["coverage"])
    kept = []
    for nd in nodes:
        if any(np.hypot(nd["cx"] - k["cx"], nd["cy"] - k["cy"]) <= dedupe
               for k in kept):
            continue
        kept.append(nd)
    kept.sort(key=lambda nd: (nd["cy"], nd["cx"]))
    for i, nd in enumerate(kept):
        nd["node_id"] = "CLN%02d" % (i + 1)
    return kept, best_by_zone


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
