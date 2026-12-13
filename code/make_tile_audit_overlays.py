#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐块对照验收叠加图生成器（tile audit overlays, 2026-12-13）。

只读现有数据、不改生产代码、不跑新提取：
  - 原图：qa/tiles/<tile>/<tile>_full_8px.png（3200x2400）
  - 正式拓扑：qa/tiles/<tile>/params.json -> formal_topology（nodes/segments）
  - 提取骨架：stitch_result_65tiles.json 里 tiles[].skeleton_path（3200x2400 灰度）
  - 观测登记：qa/stitch_pilot/observation_registry.json（arc/arc_endpoint/
    boundary_crossing/clip_zone/eyelet_node）
  - OCR 文字框：qa/tiles/<tile>/ocr_merged.json（仅 12 块有；没有的不编）
  - 冻结真值只在 T_r03_c04：code/truth_T_r03_c04.json +
    qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json

每块输出到 qa/tile_audit_20261213/<tile>/：
  <tile>_orig.png    原图复制
  <tile>_overlay.png 原图打底 + 骨架红半透明 + 段 path_px 红 2px 折线
                     + 节点黄圈 + machine_id 标签 + 卡扣眼孔青圈
                     + 边界穿越品红方块 + 有 OCR 的块加绿框（IoU 去重后，只画框不画字）
  <tile>_audit.json  bbox、各类计数、OCR 有无、文件清单、来源路径

图例：红=提取骨架与段、黄=节点、青=卡扣眼孔、品红=边界穿越、绿=OCR。
坐标：节点/段用 params 里的 px / path_px（已是像素坐标）；
眼孔/边界穿越用 drawing 坐标经 bbox 换算：px=(x-x0)*8，py=(y1-y)*8。

试点：--pilot 只对 T_r03_c04 做冻结真值逐项对照，从 metrics 的明细清单
重新数节点 TP/FN/FP 与边 TP/FP/FN，与冻结指标 11/13/2、6/16/1 比对，
对不上即退出码 1、不得批量。

用法：
  python3 code/make_tile_audit_overlays.py --tiles T_r03_c04 --pilot
  python3 code/make_tile_audit_overlays.py --tiles ALL
"""
import sys, os, json, shutil, hashlib, argparse
sys.path.insert(0, '/home/hatch/workspace/.pylibs')
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_ROOT = os.path.join(BASE, 'qa', 'tile_audit_20261213')

FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

RED = (255, 0, 0)
YELLOW = (235, 200, 0)
CYAN = (0, 200, 200)
MAGENTA = (255, 0, 200)
GREEN = (0, 170, 0)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)

EXPECTED_NODES = (11, 13, 2)   # TP, FP, FN（冻结指标）
EXPECTED_EDGES = (6, 16, 1)    # TP, FP, FN（冻结指标）

# OCR 框去重（R19-33；whole_说明曾称此问题为“R19-13（新）”，但台账 R19-13
# 已是 GPT 复核 F1 端点配对项，为免撞号本项登记为 R19-33）：
# 多角度 OCR 对同一处印刷出多条旋转角度不同的重复读数，旧版把框全部画出
# 即重影；绿字标签与底图印刷错位重叠，是重影的另一半来源，故只画框不画字。
# 去重法：旋转四边形的多边形 IoU 做 NMS，IoU >= 阈值只留置信度最高的一条。
# 阈值 OCR_IOU_DEDUP = 0.5（标准 NMS 值，非魔法数字；校准见下）：
#   12 块实测 9089 条：0.5 压掉 427 条（4.7%），抽查被压的均为同处印刷的
#   重叠读数（如“副驾安全气囊开关”/“副驾安全”、“Terminal”/“TerminalSeal”，
#   不同 source_rot_deg 的两次读数）；0.3 会压掉 15.4%（含相邻不同格），
#   0.7 只压 44 条、去不掉重影。多边形 IoU 比轴对齐框更贴合旋转框、
#   略精细，故用它不用 AABB：同口径复核，AABB-NMS@0.5 会压掉 436 条
#   （多边形 IoU 为 427 条），被压对（多边形 IoU>=0.5 的 531 对）上
#   AABB IoU 中位 0.58——AABB 并非判不出重复，只是略粗。
#   （旧注“AABB IoU 中位仅 0.21”已删：任何配对定义下都复现不出，
#   见台账 §四十六双查修补；核对见 qa/r19-33_quad_iou_crosscheck_20261213/。）
OCR_IOU_DEDUP = 0.5


def _poly_area(poly):
    """多边形面积（鞋带公式；poly 为 [(x, y), ...]，顶点按序）"""
    a = 0.0
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        a += x1 * y2 - x2 * y1
    return abs(a) * 0.5


def _clip_halfplane(poly, ax, ay, bx, by):
    """Sutherland-Hodgman：用有向边 a->b 的左侧半平面裁 poly。
    凸四边形求交用此法精确，无需 shapely（叠加图生成器只依赖 numpy/PIL）。"""
    if not poly:
        return []
    out = []
    # 叉积 >0 表示点在边 a->b 左侧（含边上）
    def cross(px, py):
        return (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    def intersect(p1, p2):
        x1, y1 = p1
        x2, y2 = p2
        d = (bx - ax) * (y2 - y1) - (by - ay) * (x2 - x1)
        if abs(d) < 1e-12:
            return p1
        t = ((bx - ax) * (ay - y1) - (by - ay) * (ax - x1)) / d
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
    prev, prev_in = poly[-1], cross(*poly[-1]) >= -1e-9
    for cur in poly:
        cur_in = cross(*cur) >= -1e-9
        if cur_in:
            if not prev_in:
                out.append(intersect(prev, cur))
            out.append(cur)
        elif prev_in:
            out.append(intersect(prev, cur))
        prev, prev_in = cur, cur_in
    return out


def quad_iou(a, b):
    """两旋转四边形（各 4 个 (x, y) 点）的多边形 IoU；退化框（面积 0）返回 0。
    前提：输入须为按序顶点（简单四边形，不自交）；顶点顺序错乱/自交四边形
    不在约定内，结果无定义（不抛错，见 code/test_ocr_overlay_dedup.py 前提用例）。
    先用 AABB 判不交剪枝：AABB 不交则多边形必不交，IoU 为 0。"""
    ax = [p[0] for p in a]
    ay = [p[1] for p in a]
    bx = [p[0] for p in b]
    by = [p[1] for p in b]
    if max(ax) < min(bx) or max(bx) < min(ax) or max(ay) < min(by) or max(by) < min(ay):
        return 0.0
    area_a = _poly_area(a)
    area_b = _poly_area(b)
    if area_a <= 0.0 or area_b <= 0.0:
        return 0.0
    inter_poly = list(a)
    # 裁剪多边形 b 须为逆时针（内侧在边左侧）；box4 顶点方向不一，先归一化。
    b_ccw = list(b)
    signed = 0.0
    for (x1, y1), (x2, y2) in zip(b, b[1:] + b[:1]):
        signed += x1 * y2 - x2 * y1
    if signed < 0:
        b_ccw = list(reversed(b))
    for i in range(4):
        inter_poly = _clip_halfplane(inter_poly, b_ccw[i][0], b_ccw[i][1],
                                     b_ccw[(i + 1) % 4][0], b_ccw[(i + 1) % 4][1])
        if not inter_poly:
            return 0.0
    inter = _poly_area(inter_poly)
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def dedup_ocr_boxes(entries):
    """OCR 框 NMS 去重：按置信度降序，IoU >= OCR_IOU_DEDUP 的只留最高一条。
    置信度相同时按 ocr_merged.json 原顺序（先出现者留），结果确定。
    返回 (kept_entries, n_suppressed)。无有效 box4 的条目不画框、不计入压制数；
    故 audit.json 里“画出 + 压掉 = 条目”仅在全部条目都有有效 box4 时成立
    （本批 12 块实测 9089 条全有 box4，恒等式成立，见台账 §四十六）。
    只去重叠加图的绘制，不改 ocr_merged.json 与任何提取数据。"""
    valid = []
    for idx, o in enumerate(entries):
        box4 = o.get('box4') or []
        if len(box4) == 4:
            valid.append((idx, o, [(float(x), float(y)) for x, y in box4]))
    order = sorted(valid, key=lambda t: (-float(t[1].get('confidence') or 0.0), t[0]))
    kept, kept_polys = [], []
    for idx, o, poly in order:
        if any(quad_iou(poly, kp) >= OCR_IOU_DEDUP for kp in kept_polys):
            continue
        kept.append(o)
        kept_polys.append(poly)
    return kept, len(valid) - len(kept)


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def d2p(bbox, x, y):
    """drawing 坐标 -> 像素坐标（px_per_unit=8，y 翻转）。"""
    return ((x - bbox[0]) * 8.0, (bbox[3] - y) * 8.0)


def text_halo(d, xy, s, fnt, fill, bounds=(3200, 2400), halo=WHITE, w=3):
    x, y = xy
    bb = d.textbbox((0, 0), s, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x = max(4, min(x, bounds[0] - tw - 4))
    y = max(4, min(y, bounds[1] - th - 4))
    for dx in range(-w, w + 1):
        for dy in range(-w, w + 1):
            if dx * dx + dy * dy <= w * w:
                d.text((x + dx, y + dy), s, font=fnt, fill=halo)
    d.text((x, y), s, font=fnt, fill=fill)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def pilot_check_r03c04():
    """从 metrics 明细清单重新数 TP/FP/FN，与冻结指标比对。返回 dict。"""
    metrics = json.load(open(os.path.join(
        BASE, 'qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json')))
    truth = json.load(open(os.path.join(BASE, 'code/truth_T_r03_c04.json')))
    params = json.load(open(os.path.join(
        BASE, 'qa/tiles/T_r03_c04/params.json')))
    fm = metrics['formal']
    ft = params['formal_topology']
    segs = {s['seg_id']: s for s in ft['segments']}

    # 节点：逐项数明细清单（不是只抄汇总数）
    n_tp = len(fm['node_pairs_complete'])
    n_fn = len(fm['errors']['missed_truth_nodes'])
    n_fp = len(fm['errors']['extra_machine_nodes'])
    # 交叉核对：TP+FN 应等于可比真值节点数；TP+FP+位置对但类型错的 1 个 = 机器节点总数
    n_position = len(fm['node_pairs_position'])
    n_machine = len(ft['nodes'])

    # 边：可比真值边 = 两端都在位置配对里的真值边
    pos_pairs = fm['node_pairs_position']
    truth_edge_set = {}
    for e in truth['edges']:
        if e['a'] in pos_pairs and e['b'] in pos_pairs:
            truth_edge_set[tuple(sorted((pos_pairs[e['a']], pos_pairs[e['b']])))] = e
    wrong_route = {w['seg_id'] for w in fm['errors']['wrong_route_edges']}
    e_tp = 0
    for sid, s in segs.items():
        pair = tuple(sorted(s['end_nodes']))
        if pair in truth_edge_set and sid not in wrong_route:
            e_tp += 1
    e_fp = len(segs) - e_tp
    e_fn = len(fm['errors']['missed_comparable_edges'])

    ok_nodes = (n_tp, n_fp, n_fn) == EXPECTED_NODES
    ok_edges = (e_tp, e_fp, e_fn) == EXPECTED_EDGES
    ok_summary = (fm['node_tp'], fm['node_fp'], fm['node_fn']) == EXPECTED_NODES \
        and (fm['edge_tp'], fm['edge_fp_false_connections'], fm['edge_fn']) == EXPECTED_EDGES
    result = {
        'tile': 'T_r03_c04',
        'truth_nodes': len(truth['nodes']),
        'truth_edges': len(truth['edges']),
        'machine_nodes': n_machine,
        'machine_segments': len(segs),
        'comparable_truth_nodes': n_position,
        'comparable_truth_edges': len(truth_edge_set),
        'nodes_recounted': {'TP': n_tp, 'FP': n_fp, 'FN': n_fn},
        'nodes_expected': {'TP': EXPECTED_NODES[0], 'FP': EXPECTED_NODES[1],
                           'FN': EXPECTED_NODES[2]},
        'nodes_summary_in_metrics': {'TP': fm['node_tp'], 'FP': fm['node_fp'],
                                     'FN': fm['node_fn']},
        'edges_recounted': {'TP': e_tp, 'FP': e_fp, 'FN': e_fn},
        'edges_expected': {'TP': EXPECTED_EDGES[0], 'FP': EXPECTED_EDGES[1],
                           'FN': EXPECTED_EDGES[2]},
        'edges_summary_in_metrics': {'TP': fm['edge_tp'],
                                     'FP': fm['edge_fp_false_connections'],
                                     'FN': fm['edge_fn']},
        'nodes_match': bool(ok_nodes),
        'edges_match': bool(ok_edges),
        'summary_match': bool(ok_summary),
        'consistency': {
            # FN 分两类：位置对上但类型错（N15，1 个，既在 position 配对里
            # 又在 missed 里）与位置没对上（IP53，1 个）；
            # TP+FN = position 配对数 + 类型错数
            'node_tp_plus_fn_eq_position_plus_type_bad':
                (n_tp + n_fn) == (n_position + sum(
                    1 for lab in fm['errors']['missed_truth_nodes']
                    if lab in pos_pairs)),
            'node_fn_type_bad': sum(
                1 for lab in fm['errors']['missed_truth_nodes']
                if lab in pos_pairs),
            'node_fn_not_position_matched': sum(
                1 for lab in fm['errors']['missed_truth_nodes']
                if lab not in pos_pairs),
            'machine_nodes_eq_tp_fp_plus_type_bad_1': (n_tp + n_fp + 1) == n_machine,
            'edge_tp_plus_fn_eq_comparable': (e_tp + e_fn) == len(truth_edge_set),
        },
        'verdict': 'PASS' if (ok_nodes and ok_edges and ok_summary) else 'FAIL',
        'metrics_file': 'qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json',
        'truth_file': 'code/truth_T_r03_c04.json',
    }
    return result


def build_tile(tile, stitch_entry, registry_by_tile, pilot_result=None):
    tile_dir = os.path.join(BASE, 'qa', 'tiles', tile)
    out_dir = os.path.join(OUT_ROOT, tile)
    os.makedirs(out_dir, exist_ok=True)

    orig_rel = 'qa/tiles/%s/%s_full_8px.png' % (tile, tile)
    orig_path = os.path.join(BASE, orig_rel)
    params = json.load(open(os.path.join(tile_dir, 'params.json')))
    bbox = params['bbox_drawing']
    ft = params.get('formal_topology') or {}
    nodes = ft.get('nodes') or []
    segments = ft.get('segments') or []
    obs = registry_by_tile.get(tile, {})
    arcs = obs.get('arc', [])
    endpoints = obs.get('arc_endpoint', [])
    eyelets = obs.get('eyelet_node', [])
    crossings = obs.get('boundary_crossing', [])
    clip_zones = obs.get('clip_zone', [])

    ocr_path = os.path.join(tile_dir, 'ocr_merged.json')
    objects_path = os.path.join(tile_dir, 'objects.json')
    has_ocr = os.path.exists(ocr_path)
    ocr_entries = []
    if has_ocr:
        ocr_entries = json.load(open(ocr_path))

    # ---- 原图复制 ----
    orig_out = os.path.join(out_dir, '%s_orig.png' % tile)
    shutil.copyfile(orig_path, orig_out)

    # ---- 叠加图 ----
    base = Image.open(orig_path).convert('RGB')
    W, H = base.size
    # 骨架：灰度图里 >0 的像素画红色半透明
    skel_path = os.path.join(BASE, stitch_entry['skeleton_path'])
    skel = np.array(Image.open(skel_path).convert('L'))
    assert skel.shape == (H, W), (tile, skel.shape, (H, W))
    mask = skel > 0
    overlay_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    overlay_rgba[..., 0] = 255
    overlay_rgba[..., 3] = np.where(mask, 110, 0).astype(np.uint8)
    img = Image.alpha_composite(
        base.convert('RGBA'), Image.fromarray(overlay_rgba, 'RGBA')).convert('RGB')
    d = ImageDraw.Draw(img)

    # 段 path_px 折线：红 2px
    for s in segments:
        pts = [(float(px), float(py)) for px, py in (s.get('path_px') or [])]
        if len(pts) >= 2:
            d.line(pts, fill=RED, width=2, joint='curve')

    # OCR 文字框：只画框，不画字（R19-33）。
    # 旧版框全部画出 + 每个框旁画绿字标签：多角度 OCR 对同一处印刷出多条
    # 旋转角度不同的重复读数，框与字都重影糊片、遮住表格；绿字与底图印刷
    # 错位重叠，即使框去重后字仍是重影。框已能标出 OCR 覆盖范围，字不画。
    # 框先按多边形 IoU 做 NMS（dedup_ocr_boxes，阈值 OCR_IOU_DEDUP），
    # 重复读数只留置信度最高的一条。
    ocr_boxes_drawn = 0
    ocr_boxes_suppressed = 0
    if has_ocr:
        kept_ocr, ocr_boxes_suppressed = dedup_ocr_boxes(ocr_entries)
        for o in kept_ocr:
            box4 = o.get('box4') or []
            if len(box4) == 4:
                poly = [(float(x), float(y)) for x, y in box4]
                d.line(poly + [poly[0]], fill=GREEN, width=3)
                ocr_boxes_drawn += 1

    # 卡扣眼孔：青圈（半径 r_px）
    for e in eyelets:
        drawing = e.get('drawing')
        if not drawing:
            continue
        px, py = d2p(bbox, float(drawing[0]), float(drawing[1]))
        r = max(8.0, float(e.get('r_px') or 17))
        d.ellipse([px - r, py - r, px + r, py + r], outline=CYAN, width=5)

    # 边界穿越：品红方块
    for b in crossings:
        drawing = b.get('drawing')
        if not drawing:
            continue
        px, py = d2p(bbox, float(drawing[0]), float(drawing[1]))
        s = 30
        d.rectangle([px - s, py - s, px + s, py + s], outline=MAGENTA, width=6)

    # 节点：黄圈 + machine_id 标签
    f_node = font(40, bold=True)
    for n in nodes:
        px, py = n.get('px') or (None, None)
        if px is None:
            drawing = n.get('drawing_xy')
            if not drawing:
                continue
            px, py = d2p(bbox, float(drawing[0]), float(drawing[1]))
        px, py = float(px), float(py)
        r = 30
        d.ellipse([px - r, py - r, px + r, py + r], outline=YELLOW, width=6)
        text_halo(d, (px + 38, py - 52), str(n.get('machine_id', '')),
                  f_node, (180, 150, 0), bounds=(W, H))

    overlay_out = os.path.join(out_dir, '%s_overlay.png' % tile)
    img.save(overlay_out)

    files = []
    for name in ['%s_orig.png' % tile, '%s_overlay.png' % tile]:
        p = os.path.join(out_dir, name)
        files.append({'name': name, 'bytes': os.path.getsize(p),
                      'sha256': sha256_file(p)})

    audit = {
        'tile': tile,
        'generated_by': 'code/make_tile_audit_overlays.py',
        'bbox_drawing': bbox,
        'px_per_unit': params.get('px_per_unit'),
        'image_size_px': [W, H],
        'counts': {
            'nodes_formal': len(nodes),
            'segments_formal': len(segments),
            'arcs': len(arcs),
            'arc_endpoints': len(endpoints),
            'eyelet_nodes': len(eyelets),
            'boundary_crossings': len(crossings),
            'clip_zones': len(clip_zones),
            'ocr_entries': len(ocr_entries),
            # 画出 + 压掉 = 条目 的前提：全部条目都有有效 box4（无 box4 的条目
            # 不画框也不计压制，见 dedup_ocr_boxes docstring；本批 12 块全有 box4）。
            'ocr_boxes_drawn': ocr_boxes_drawn if has_ocr else 0,
            'ocr_boxes_suppressed_by_iou': ocr_boxes_suppressed if has_ocr else 0,
            # 只画框不画字（R19-33）：绿字标签已取消，该计数恒为 0，键保留防旧读数报错。
            'ocr_text_labels_drawn': 0,
        },
        'ocr': {
            'has_ocr': has_ocr,
            'source': ('qa/tiles/%s/ocr_merged.json' % tile) if has_ocr else None,
            'note': ('无 OCR 数据' if not has_ocr else
                     '绿框按多边形 IoU>=%.2f 去重后画，重复读数只留置信度最高一条；'
                     '不画绿字标签（标签与底图印刷错位重影）' % OCR_IOU_DEDUP),
        },
        'objects_json_present': os.path.exists(objects_path),
        'formal_topology_empty': (len(nodes) == 0 and len(segments) == 0),
        'sources': {
            'orig': orig_rel,
            'params': 'qa/tiles/%s/params.json' % tile,
            'skeleton': stitch_entry['skeleton_path'],
            'skeleton_sha256': stitch_entry.get('skeleton_sha256'),
            'skeleton_run_id': stitch_entry.get('run_id'),
            'observation_registry': 'qa/stitch_pilot/observation_registry.json',
            'ocr_merged': ('qa/tiles/%s/ocr_merged.json' % tile) if has_ocr else None,
            'objects': ('qa/tiles/%s/objects.json' % tile) if os.path.exists(objects_path) else None,
        },
        'files': files,
    }
    if pilot_result is not None:
        audit['pilot_frozen_truth_check'] = pilot_result
    with open(os.path.join(out_dir, '%s_audit.json' % tile), 'w') as f:
        json.dump(audit, f, ensure_ascii=False, indent=1)
    audit['files'].append({'name': '%s_audit.json' % tile,
                           'bytes': os.path.getsize(
                               os.path.join(out_dir, '%s_audit.json' % tile)),
                           'sha256': None})
    # audit.json 自身写进清单后不再改文件（sha256 留空避免自指）；重写一次把清单补全
    with open(os.path.join(out_dir, '%s_audit.json' % tile), 'w') as f:
        json.dump(audit, f, ensure_ascii=False, indent=1)
    return audit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tiles', required=True,
                    help='逗号分隔的图块名，或 ALL')
    ap.add_argument('--pilot', action='store_true',
                    help='对 T_r03_c04 做冻结真值逐项对照')
    args = ap.parse_args()

    stitch = json.load(open(os.path.join(
        BASE, 'qa/stitch_pilot/stitch_result_65tiles.json')))
    stitch_by_tile = {t['tile']: t for t in stitch['tiles']}
    registry = json.load(open(os.path.join(
        BASE, 'qa/stitch_pilot/observation_registry.json')))
    registry_by_tile = {}
    for o in registry['observations']:
        registry_by_tile.setdefault(o['tile'], {}).setdefault(o['kind'], []).append(o)

    if args.tiles == 'ALL':
        tiles = [t['tile'] for t in stitch['tiles']]
    else:
        tiles = [t.strip() for t in args.tiles.split(',') if t.strip()]

    pilot_result = None
    if args.pilot:
        if 'T_r03_c04' not in tiles:
            raise SystemExit('--pilot 要求图块列表包含 T_r03_c04')
        pilot_result = pilot_check_r03c04()
        print('PILOT T_r03_c04:', json.dumps(pilot_result, ensure_ascii=False))
        if pilot_result['verdict'] != 'PASS':
            raise SystemExit('试点对照 FAIL：冻结指标对不上，停止批量')

    total_bytes = 0
    for tile in tiles:
        audit = build_tile(tile, stitch_by_tile[tile], registry_by_tile,
                           pilot_result if tile == 'T_r03_c04' else None)
        tb = sum(f['bytes'] for f in audit['files'])
        total_bytes += tb
        print('%s nodes=%d segs=%d arcs=%d endpoints=%d eyelets=%d crossings=%d '
              'clip=%d ocr=%s bytes=%d' % (
                  tile, audit['counts']['nodes_formal'],
                  audit['counts']['segments_formal'], audit['counts']['arcs'],
                  audit['counts']['arc_endpoints'], audit['counts']['eyelet_nodes'],
                  audit['counts']['boundary_crossings'], audit['counts']['clip_zones'],
                  audit['counts']['ocr_entries'], tb))
    print('TILES=%d TOTAL_BYTES=%d' % (len(tiles), total_bytes))


if __name__ == '__main__':
    main()
