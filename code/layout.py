# -*- coding: utf-8 -*-
"""版面分区：只吃渲染像素（需求R13/R21/R23，GPT第五轮复审P0-4）。

两级分区：
  第一级（整图概览，1px/单位）：分格算特征（几何密度/网格线密度/
    文字笔画密度），格分类后连通成区——排板区/大表区/技术要求区/
    标题栏区。文字笔画密度由全图与无字图之差得到（渲染层合法预处理
    的产物，仍是像素证据，不读DXF实体）。
  第二级（排板区内，tile 8px/单位）：孔位小表按表格网格特征
    （整行横线条数+矩形内文字密度）检出，区别于连接器外形。

输出 layout.json：每区 bbox（图纸坐标+源图像素坐标）/类别/置信/
依据特征，及风险区清单（表区贴近或压住疑似路径处，需求R23：
未人工确认只许候选拓扑）。本模块不读DXF、不读真值。
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw

import config

# 区类别（英文码用于叠加图绘制，中文名用于报告）
CAT_FORMBOARD = "formboard"      # 排板区
CAT_BIG_TABLE = "big_table"      # 大表区
CAT_NOTES = "notes"              # 技术要求区
CAT_TITLE = "title_block"        # 标题栏区
CAT_CAVITY = "cavity_table"      # 孔位小表（排板区内）
CAT_CN = {CAT_FORMBOARD: "排板区", CAT_BIG_TABLE: "大表区",
          CAT_NOTES: "技术要求区", CAT_TITLE: "标题栏区",
          CAT_CAVITY: "孔位小表"}
CAT_COLOR = {CAT_FORMBOARD: (0, 160, 0), CAT_BIG_TABLE: (255, 0, 0),
             CAT_NOTES: (255, 140, 0), CAT_TITLE: (200, 0, 200),
             CAT_CAVITY: (0, 0, 255)}
RISK_COLOR = (255, 200, 0)

# 格类别码
_CELL_EMPTY, _CELL_FORM, _CELL_TABLE, _CELL_NOTES = 0, 1, 2, 3


def load_gray(path):
    """PIL读灰度图（中文路径安全，需求R16）。"""
    return np.array(Image.open(path).convert("L"))


def binarize(gray):
    """Otsu二值化：前景（墨迹）=255。"""
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return (bw < 128).astype(np.uint8) * 255


def grid_mask(fg, kernel_len):
    """长横/长竖线形态学开运算 → 网格线掩膜（表格 ruling 特征）。"""
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_len, 1))
    h = cv2.morphologyEx(fg, cv2.MORPH_OPEN, hk)
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, kernel_len))
    v = cv2.morphologyEx(fg, cv2.MORPH_OPEN, vk)
    return cv2.bitwise_or(h, v), h, v


def _px_to_drawing(bbox, px_per_unit, x_px, y_px, h_px):
    """像素坐标 → 图纸坐标（y轴翻转：图像原点左上，图纸y向上）。"""
    x1, y1, x2, y2 = bbox
    return (x1 + x_px / px_per_unit, y2 - y_px / px_per_unit)


def _rect_px_to_drawing(bbox, px_per_unit, rect_px, h_px):
    x, y, w, h = rect_px
    dx1, dy_top = _px_to_drawing(bbox, px_per_unit, x, y, h_px)
    dx2, dy_bot = _px_to_drawing(bbox, px_per_unit, x + w, y + h, h_px)
    return [round(dx1, 1), round(dy_bot, 1), round(dx2, 1), round(dy_top, 1)]


def cell_features(full_fg, geom_fg, grid, hlines, vlines, cell):
    """分格特征：几何/文字笔画/网格（横竖分开）密度 + 横线行数。

    横竖分开是关键：排板主干是长横线，横密度不低，但竖密度实测为0；
    表格横竖都有且横线成排（行数多）。三项同达标才判表格格。
    """
    h, w = geom_fg.shape
    ny, nx = (h + cell - 1) // cell, (w + cell - 1) // cell
    text_fg = cv2.bitwise_and(full_fg, cv2.bitwise_not(geom_fg))

    def density(mask):
        m = (mask > 0).astype(np.float32)
        pad = np.zeros((ny * cell, nx * cell), np.float32)
        pad[:h, :w] = m
        return pad.reshape(ny, cell, nx, cell).mean(axis=(1, 3))

    hm = hlines > 0
    hrows = np.zeros((ny, nx), np.int32)
    for gy in range(ny):
        for gx in range(nx):
            sub = hm[gy * cell:(gy + 1) * cell, gx * cell:(gx + 1) * cell]
            if sub.size == 0:
                continue
            row_has = sub.any(axis=1)
            hrows[gy, gx] = int((row_has[1:] & ~row_has[:-1]).sum()) + \
                (1 if row_has[0] else 0)

    return {"geom": density(geom_fg), "text": density(text_fg),
            "grid": density(grid), "h": density(hlines),
            "v": density(vlines), "hrows": hrows, "ny": ny, "nx": nx}


def classify_cells(feats):
    """格分类：表格（横竖密度+横线行数三达标）> 说明 > 排板 > 空。"""
    geom, text, grid = feats["geom"], feats["text"], feats["grid"]
    lab = np.full(geom.shape, _CELL_EMPTY, np.uint8)
    has_ink = (geom + text) >= config.LAYOUT_EMPTY_DENSITY_MAX
    lab[has_ink] = _CELL_FORM
    notes = (text >= config.LAYOUT_TEXT_DENSITY_MIN) & \
            (grid < config.LAYOUT_GRID_DENSITY_MIN) & \
            (geom < config.LAYOUT_NOTES_GEOM_MAX)
    lab[notes] = _CELL_NOTES
    table = (feats["h"] >= config.LAYOUT_H_DENSITY_MIN) & \
            (feats["v"] >= config.LAYOUT_V_DENSITY_MIN) & \
            (feats["hrows"] >= config.LAYOUT_HROWS_MIN)
    lab[table] = _CELL_TABLE
    return lab


def _components(lab, code, close_cells):
    """同类格连通域（先闭运算连邻近同类格）。返回 [(mask, bbox格坐标)]。"""
    m = (lab == code).astype(np.uint8)
    if close_cells > 0:
        k = cv2.getStructuringElement(
            cv2.MORPH_RECT, (2 * close_cells + 1, 2 * close_cells + 1))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k)
    n, comp = cv2.connectedComponents(m, connectivity=8)
    out = []
    for i in range(1, n):
        ys, xs = np.where(comp == i)
        if len(xs) == 0:
            continue
        out.append((comp == i, (int(xs.min()), int(ys.min()),
                                int(xs.max()) + 1, int(ys.max()) + 1)))
    return out


def _split_by_projection(rect_px, grid, gap_px, tol_frac=0.0, axes=(0, 1)):
    """表格块按网格投影空列/空行切分（分开贴连的相邻表）。递归一层。

    tol_frac>0 时投影<=tol_frac*边长视为无内容（图框贯穿线场景，
    标题栏用）；默认0严格零投影（孔位小表用，防把单表切碎）。
    axes 控制切分方向：0=按列切（分左右相邻表），1=按行切。
    """
    x, y, w, h = rect_px
    parts = [(x, y, w, h)]

    def split_axis(rect, axis):
        rx, ry, rw, rh = rect
        s = grid[ry:ry + rh, rx:rx + rw] > 0
        prof = s.sum(axis=axis)
        tol = max(0, int(tol_frac * (rh if axis == 0 else rw)))
        cuts, run, start = [], 0, None
        for i, v in enumerate(prof):
            if v <= tol:
                if run == 0:
                    start = i
                run += 1
            else:
                if run >= gap_px and start > 0:
                    cuts.append((start, i))
                run, start = 0, None
        if not cuts:
            return [rect]
        segs, prev = [], 0
        for a, b in cuts:
            if a > prev:
                segs.append((prev, a))
            prev = b
        if prev < len(prof):
            segs.append((prev, len(prof)))
        if len(segs) <= 1:
            return [rect]
        out = []
        for a, b in segs:
            if axis == 0:  # 按列切（prof沿x）
                out.append((rx + a, ry, b - a, rh))
            else:
                out.append((rx, ry + a, rw, b - a))
        return out

    changed = True
    rounds = 0
    while changed and rounds < 3:
        changed, rounds = False, rounds + 1
        new = []
        for r in parts:
            cur = [r]
            for axis in axes:
                nxt = []
                for t in cur:
                    nxt.extend(split_axis(t, axis))
                cur = nxt
            if len(cur) != 1:
                changed = True
            new.extend(cur)
        parts = new
    return parts


def _zone_confidence(cat, mean_feats):
    """启发式置信（候选状态下的人工复核优先级参考，非验收结论）。"""
    g = float(mean_feats.get("grid", 0.0))
    t = float(mean_feats.get("text", 0.0))
    geo = float(mean_feats.get("geom", 0.0))
    if cat in (CAT_BIG_TABLE, CAT_TITLE, CAT_CAVITY):
        c = 0.5 + min(0.5, g * 2.5)
    elif cat == CAT_NOTES:
        c = 0.5 + min(0.5, t * 12.0)
    else:  # formboard：有几何、网格低
        c = 0.5 + min(0.5, geo * 3.0) - min(0.3, g * 2.0)
    return round(max(0.05, min(0.99, c)), 2)


def _ring_form_frac(lab, mask, cell_bbox):
    """表格块外围一格环内排板格占比（被排板区包围→孔位小表）。"""
    gx1, gy1, gx2, gy2 = cell_bbox
    ny, nx = lab.shape
    ring = np.zeros(lab.shape, bool)
    ring[max(0, gy1 - 1):min(ny, gy2 + 1), max(0, gx1 - 1):min(nx, gx2 + 1)] = True
    ring &= ~mask
    ink = ring & (lab != _CELL_EMPTY)
    if ink.sum() == 0:
        return 0.0
    return float((lab[ink] == _CELL_FORM).mean())


def _detect_title_block(geom_fg, content):
    """标题栏短核检测：标题栏线短，长核网格检不出，改短核+右下角规则。

    在内容右下搜索带内找短核网格连通块，取底边/右边贴内容界的最大块。
    返回 rect_px 或 None。
    """
    cw, ch = content[2] - content[0], content[3] - content[1]
    sx = int(content[2] - cw * config.LAYOUT_TITLE_SEARCH_W_FRAC)
    sy = int(content[3] - ch * config.LAYOUT_TITLE_SEARCH_H_FRAC)
    sub = geom_fg[sy:content[3] + 1, sx:content[2] + 1]
    grid, _, _ = grid_mask(sub, config.LAYOUT_TITLE_KERNEL_PX)
    ck = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    closed = cv2.morphologyEx(grid, cv2.MORPH_CLOSE, ck)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < config.LAYOUT_TITLE_MIN_AREA_PX:
            continue
        # 底边/右边贴内容界（容差2%图幅）
        if (sub.shape[0] - (y + h)) > ch * 0.02:
            continue
        if (sub.shape[1] - (x + w)) > cw * 0.02:
            continue
        if best is None or w * h > best[2] * best[3]:
            best = (x, y, w, h)
    if best is None:
        return None
    # 候选块可能连着上方配置表/左侧长表（图框线贯穿，投影不为零）：
    # 带容差切分后取面积达标且贴右下角的一块；切碎则回退整块
    parts = _split_by_projection(best, grid, config.LAYOUT_SPLIT_GAP_PX,
                                 tol_frac=0.03)
    parts = [p for p in parts
             if p[2] * p[3] >= config.LAYOUT_TITLE_MIN_AREA_PX]
    if not parts:
        return (sx + best[0], sy + best[1], best[2], best[3])
    corner = max(parts, key=lambda r: (r[0] + r[2]) + (r[1] + r[3]))
    return (sx + corner[0], sy + corner[1], corner[2], corner[3])


def analyze_overview(full_png, geom_png, bbox, px_per_unit):
    """第一级整图分区。返回 zones 列表（图纸坐标为主）。"""
    full_fg = binarize(load_gray(full_png))
    geom_fg = binarize(load_gray(geom_png))
    h_px, w_px = geom_fg.shape
    grid, hlines, vlines = grid_mask(geom_fg, config.LAYOUT_GRID_KERNEL_PX)
    feats = cell_features(full_fg, geom_fg, grid, hlines, vlines,
                          config.LAYOUT_CELL_PX)
    lab = classify_cells(feats)
    cell = config.LAYOUT_CELL_PX

    # 内容包围盒（像素）：全部墨迹的bbox，供标题栏相对位置规则
    ys, xs = np.where((geom_fg > 0) | (full_fg > 0))
    content = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    cw, ch = content[2] - content[0], content[3] - content[1]

    zones = []
    zid = [0]

    def add_zone(cat, rect_px, mean_feats, extra=None):
        zid[0] += 1
        z = {
            "zone_id": "Z%03d" % zid[0],
            "category": cat,
            "category_cn": CAT_CN[cat],
            "scope": "overview",
            "bbox_px": [int(v) for v in rect_px],
            "bbox_drawing": _rect_px_to_drawing(bbox, px_per_unit,
                                                rect_px, h_px),
            "area_units2": round(rect_px[2] * rect_px[3] /
                                 (px_per_unit ** 2), 1),
            "confidence": _zone_confidence(cat, mean_feats),
            "evidence": {k: round(float(v), 4) for k, v in mean_feats.items()},
            "status": "候选",
        }
        if extra:
            z["evidence"].update(extra)
        zones.append(z)
        return z

    def mean_feats_in(rect_px):
        sub = np.zeros(lab.shape, bool)
        sub[rect_px[1] // cell:(rect_px[1] + rect_px[3]) // cell + 1,
            rect_px[0] // cell:(rect_px[0] + rect_px[2]) // cell + 1] = True
        return {k: float(feats[k][sub].mean())
                for k in ("geom", "text", "grid", "h", "v")}

    # 表格区：表格格连通（不闭运算，防桥接）→ 投影切分 → 环测分
    # 大表/孔位小表 → 大表中再按位置规则认标题栏
    title_found = False
    for mask, cell_bbox in _components(lab, _CELL_TABLE, 0):
        gx1, gy1, gx2, gy2 = cell_bbox
        rect_px = (gx1 * cell, gy1 * cell,
                   (gx2 - gx1) * cell, (gy2 - gy1) * cell)
        ring_frac = _ring_form_frac(lab, mask, cell_bbox)
        for part in _split_by_projection(rect_px, grid,
                                         config.LAYOUT_SPLIT_GAP_PX):
            area_u2 = part[2] * part[3] / (px_per_unit ** 2)
            if area_u2 < config.LAYOUT_BIG_TABLE_MIN_UNITS2:
                continue
            mf = mean_feats_in(part)
            x, y, w, hh = part
            is_title = (
                (content[3] - (y + hh)) <= ch * config.LAYOUT_TITLE_BOTTOM_BAND
                and (content[2] - (x + w)) <= cw * config.LAYOUT_TITLE_RIGHT_BAND
                and hh <= ch * config.LAYOUT_TITLE_MAX_H_FRAC
                and w <= cw * config.LAYOUT_TITLE_MAX_W_FRAC)
            if is_title:
                cat = CAT_TITLE
                title_found = True
            elif ring_frac >= config.LAYOUT_CAVITY_RING_FORM_FRAC and \
                    area_u2 <= config.LAYOUT_CAVITY_MAX_UNITS2:
                cat = CAT_CAVITY
            else:
                cat = CAT_BIG_TABLE
            add_zone(cat, part, mf,
                     {"title_rule_hit": bool(is_title),
                      "ring_form_frac": round(ring_frac, 3)})

    # 标题栏兜底：长核规则没认出时短核检测（线短检不出是已知局限）
    if not title_found:
        tb = _detect_title_block(geom_fg, content)
        if tb is not None:
            add_zone(CAT_TITLE, tb, mean_feats_in(tb),
                     {"detector": "short_kernel_corner",
                      "title_rule_hit": False})
            title_found = True

    # 技术要求区：说明格连通
    for mask, (gx1, gy1, gx2, gy2) in _components(
            lab, _CELL_NOTES, config.LAYOUT_CLOSE_CELLS):
        rect_px = (gx1 * cell, gy1 * cell,
                   (gx2 - gx1) * cell, (gy2 - gy1) * cell)
        if rect_px[2] * rect_px[3] / (px_per_unit ** 2) < \
                config.LAYOUT_NOTES_MIN_UNITS2:
            continue
        mf = {k: float(feats[k][mask].mean())
              for k in ("geom", "text", "grid", "h", "v")}
        add_zone(CAT_NOTES, rect_px, mf)

    # 排板区：排板格连通，但剔除已划入表/说明/标题区的格
    taken = np.zeros(lab.shape, bool)
    for z in zones:
        x, y, w, hh = z["bbox_px"]
        taken[y // cell:(y + hh) // cell + 1,
              x // cell:(x + w) // cell + 1] = True
    lab_form = lab.copy()
    lab_form[taken] = _CELL_EMPTY
    form = []
    for mask, (gx1, gy1, gx2, gy2) in _components(
            lab_form, _CELL_FORM, config.LAYOUT_CLOSE_CELLS):
        rect_px = (gx1 * cell, gy1 * cell,
                   (gx2 - gx1) * cell, (gy2 - gy1) * cell)
        if rect_px[2] * rect_px[3] / (px_per_unit ** 2) < \
                config.LAYOUT_FORMBOARD_MIN_UNITS2:
            continue
        mf = {k: float(feats[k][mask].mean())
              for k in ("geom", "text", "grid", "h", "v")}
        form.append((rect_px[2] * rect_px[3], rect_px, mf))
    form.sort(reverse=True)
    for i, (_, rect_px, mf) in enumerate(form):
        add_zone(CAT_FORMBOARD, rect_px, mf, {"primary": i == 0})

    return zones, {"content_bbox_px": list(content),
                   "image_px": [w_px, h_px],
                   "cell_px": cell,
                   "grid_kernel_px": config.LAYOUT_GRID_KERNEL_PX,
                   "title_block_found": title_found}


def detect_cavity_tables(geom_gray, full_gray, px_per_unit):
    """第二级：tile内孔位小表检测（像素，8px/单位尺度参数）。

    判定：网格闭运算块 → 面积/横线行数/整行横线条数/矩形内文字密度
    四项达标。整行横线与文字密度两项用于区别连接器外形线团。
    返回 [(x,y,w,h,evidence), ...] 像素坐标。
    """
    fg = binarize(geom_gray)
    grid, hlines, _ = grid_mask(fg, config.LAYOUT_CAVITY_HLINE_PX)
    text_fg = cv2.bitwise_and(binarize(full_gray), cv2.bitwise_not(fg))
    ck = cv2.getStructuringElement(
        cv2.MORPH_RECT, (config.LAYOUT_CAVITY_CLOSE_PX,
                         config.LAYOUT_CAVITY_CLOSE_PX))
    closed = cv2.morphologyEx(grid, cv2.MORPH_CLOSE, ck)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    def judge(x, y, w, h):
        """单块判定：面积/横线行数/整行横线/文字密度四项。过则返回证据。"""
        if w * h < config.LAYOUT_CAVITY_MIN_AREA_PX:
            return None
        sub_h = hlines[y:y + h, x:x + w]
        n, _ = cv2.connectedComponents(sub_h, connectivity=8)
        rows = n - 1
        if rows < config.LAYOUT_CAVITY_MIN_ROWS:
            return None
        # 整行横线：逐行统计横线像素覆盖宽度比例，相邻整行合并计数
        cover = (sub_h > 0).mean(axis=1)
        full_rows = int((cover >= config.LAYOUT_CAVITY_FULLROW_FRAC).sum())
        runs, in_run = 0, False
        for v in cover >= config.LAYOUT_CAVITY_FULLROW_FRAC:
            if v and not in_run:
                runs += 1
            in_run = bool(v)
        if runs < config.LAYOUT_CAVITY_MIN_FULLROWS:
            return None
        text_density = float((text_fg[y:y + h, x:x + w] > 0).mean())
        if text_density < config.LAYOUT_CAVITY_TEXT_DENSITY_MIN:
            return None
        return {"hline_components": int(rows),
                "full_width_rows": int(runs),
                "full_row_px": full_rows,
                "text_density": round(text_density, 4),
                "grid_density": round(
                    float((grid[y:y + h, x:x + w] > 0).mean()), 4)}

    out = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        ev = judge(x, y, w, h)
        if ev is not None:
            out.append((int(x), int(y), int(w), int(h), ev))
            continue
        # 相邻两表被闭运算连成一个轮廓时整行横线占比被稀释
        # （2026-12-02 tileA IP51/IP23）：按列严格零投影切分后逐块重试
        if w * h >= config.LAYOUT_CAVITY_MIN_AREA_PX:
            for part in _split_by_projection(
                    (x, y, w, h), grid, config.LAYOUT_SPLIT_GAP_PX,
                    tol_frac=0.0, axes=(0,)):
                if part == (x, y, w, h):
                    continue
                ev2 = judge(*part)
                if ev2 is not None:
                    ev2["split_from_merged"] = True
                    out.append((int(part[0]), int(part[1]),
                                int(part[2]), int(part[3]), ev2))
    out.sort(key=lambda r: (r[1], r[0]))
    return out


def tile_risk_zones(geom_gray, rects_px, px_per_unit):
    """风险区（R23）：表区外扩带内有疑似路径像素，或表区内有非网格
    墨迹（疑似路径被压进表区）。返回 [{bbox_px, reason, path_px}]。"""
    fg = binarize(geom_gray)
    grid, _, _ = grid_mask(fg, config.LAYOUT_CAVITY_HLINE_PX)
    pathish = cv2.bitwise_and(fg, cv2.bitwise_not(grid))
    band = config.LAYOUT_RISK_BAND_PX
    risks = []
    for (x, y, w, h) in rects_px:
        # 表区内非网格墨迹
        inside = int((pathish[y:y + h, x:x + w] > 0).sum())
        if inside >= config.LAYOUT_RISK_PATH_MIN_PX:
            risks.append({"bbox_px": [x, y, w, h],
                          "reason": "表区内有非网格墨迹（疑似路径被压进表区）",
                          "path_px": inside})
        # 外扩带内疑似路径像素
        x1, y1 = max(0, x - band), max(0, y - band)
        x2, y2 = min(fg.shape[1], x + w + band), min(fg.shape[0], y + h + band)
        ring = np.zeros(fg.shape, np.uint8)
        ring[y1:y2, x1:x2] = 255
        ring[y:y + h, x:x + w] = 0
        near = int(((pathish > 0) & (ring > 0)).sum())
        if near >= config.LAYOUT_RISK_PATH_MIN_PX:
            risks.append({"bbox_px": [x1, y1, x2 - x1, y2 - y1],
                          "reason": "表区外扩%dpx带内有疑似路径像素（贴近路径）" % band,
                          "path_px": near})
    return risks


def zones_for_tile(layout, tile_bbox, px_per_unit, shape,
                   categories=(CAT_BIG_TABLE, CAT_TITLE, CAT_CAVITY)):
    """把 layout 中与 tile 相交的指定类区映射为 tile 像素矩形
    （默认大表/标题栏/孔位小表区）。返回 (rects_px, zone_ids)。
    坐标换算与渲染一致。"""
    tx1, ty1, tx2, ty2 = tile_bbox
    h_px = shape[0]
    rects, ids = [], []
    for z in layout["zones"]:
        if z["category"] not in categories:
            continue
        zx1, zy1, zx2, zy2 = z["bbox_drawing"]
        ix1, iy1 = max(zx1, tx1), max(zy1, ty1)
        ix2, iy2 = min(zx2, tx2), min(zy2, ty2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        px = int(round((ix1 - tx1) * px_per_unit))
        py = int(round((ty2 - iy2) * px_per_unit))
        pw = int(round((ix2 - ix1) * px_per_unit))
        ph = int(round((iy2 - iy1) * px_per_unit))
        rects.append((px, py, pw, ph))
        ids.append(z["zone_id"])
    return rects, ids


def notes_for_tile(layout, tile_bbox, px_per_unit, shape):
    """技术要求区（CAT_NOTES）映射为 tile 像素矩形（GPT 第九轮
    P1-02，2026-12-06）：Q4「技术要求文字不提取」按区域排除，
    不只靠关键词。返回 (rects_px, zone_ids)。"""
    return zones_for_tile(layout, tile_bbox, px_per_unit, shape,
                          categories=(CAT_NOTES,))


def save_zone_overlay(gray_png, zones, out_path, risks=None, scale=1.0):
    """分区叠加图：原图灰 + 区框（类别色）+ 区号/类别码 + 风险框。"""
    img = Image.open(gray_png).convert("RGB")
    if scale != 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    d = ImageDraw.Draw(img)
    for z in zones:
        x, y, w, h = [v * scale for v in z["bbox_px"]]
        col = CAT_COLOR.get(z["category"], (128, 128, 128))
        d.rectangle([x, y, x + w, y + h], outline=col, width=max(2, int(3 * scale)))
        d.text((x + 4, y + 3), "%s %s" % (z["zone_id"], z["category"]),
               fill=col)
    for r in risks or []:
        x, y, w, h = [v * scale for v in r["bbox_px"]]
        d.rectangle([x, y, x + w, y + h], outline=RISK_COLOR,
                    width=max(2, int(3 * scale)))
    img.save(str(out_path))
    return out_path
