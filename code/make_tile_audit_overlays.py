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
                     + 边界穿越品红方块 + 有 OCR 的块加绿文字框与文字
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

    # OCR 文字框：绿框 + 文字（仅有 ocr_merged.json 的块）。
    # 多角度 OCR 会对同一处文字出多条重复读数：框全部画出，文字只画一次
    #（同一文字在 24px 格内重复出现时去重），否则满屏重叠无法看。
    if has_ocr:
        f_ocr = font(26)
        seen_text = set()
        n_ocr_text_drawn = 0
        for o in ocr_entries:
            box4 = o.get('box4') or []
            text = (o.get('text') or '').strip()
            if len(box4) == 4:
                poly = [(float(x), float(y)) for x, y in box4]
                d.line(poly + [poly[0]], fill=GREEN, width=3)
            if text:
                cx, cy = float(o.get('cx', 0)), float(o.get('cy', 0))
                key = (text, int(cx // 24), int(cy // 24))
                if key in seen_text:
                    continue
                seen_text.add(key)
                n_ocr_text_drawn += 1
                text_halo(d, (cx + 6, cy - 14), text, f_ocr, GREEN, bounds=(W, H), w=2)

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
            'ocr_text_labels_drawn': n_ocr_text_drawn if has_ocr else 0,
        },
        'ocr': {
            'has_ocr': has_ocr,
            'source': ('qa/tiles/%s/ocr_merged.json' % tile) if has_ocr else None,
            'note': '无 OCR 数据' if not has_ocr else None,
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
