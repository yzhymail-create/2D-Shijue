# -*- coding: utf-8 -*-
"""整图核对图绘制：只画图，不改识别代码。
数据源：65 块 round 6 新 params.json 正式拓扑（已 BBOX 修正）+ 候选拓扑补充。
路径 = 正式段按端点 4mm 相连的连通片；长度用 pixel_chain_len（链点跳变已剔除，见 build 备注）。
底图 qa/overview.png：px = x - 25559.06, py = 1139.07 - y（已验证 82.5% 链点落黑线）。
"""
import json, math, os
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.expanduser('~/workspace/harness_2d_reverse')
OUT = os.path.join(ROOT, 'qa/stitch_pilot/whole_image_check_20261208')
SCALE = 2.0  # px per drawing unit
X0, YTOP = 25559.06, 1139.07
FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def X(x): return (x - X0) * SCALE
def Y(y): return (YTOP - y) * SCALE
def font(path, size): return ImageFont.truetype(path, size)

PALETTE = ['#D32F2F', '#1565C0', '#2E7D32', '#EF6C00', '#6A1B9A', '#00897B',
           '#5D4037', '#C2185B', '#283593', '#7CB342', '#F9A825', '#4DD0E1']

def split_runs(chain, max_step=3.5):
    runs, cur = [], [chain[0]]
    for a, b in zip(chain, chain[1:]):
        if math.hypot(a[0]-b[0], a[1]-b[1]) > max_step:
            if len(cur) >= 2: runs.append(cur)
            cur = [b]
        else:
            cur.append(b)
    if len(cur) >= 2: runs.append(cur)
    return runs

def draw_polyline(dr, pts, fill, width):
    xy = [(X(x), Y(y)) for x, y in pts]
    if len(xy) >= 2:
        dr.line(xy, fill=fill, width=width, joint='curve')

def draw_dashed(dr, pts, fill, width, dash=14, gap=10):
    xy = [(X(x), Y(y)) for x, y in pts]
    for a, b in zip(xy, xy[1:]):
        L = math.hypot(b[0]-a[0], b[1]-a[1])
        if L == 0: continue
        n = int(L // (dash + gap)) + 1
        for i in range(n):
            t0 = i * (dash + gap) / L; t1 = min(1.0, t0 + dash / L)
            p0 = (a[0] + (b[0]-a[0]) * t0, a[1] + (b[1]-a[1]) * t0)
            p1 = (a[0] + (b[0]-a[0]) * t1, a[1] + (b[1]-a[1]) * t1)
            dr.line([p0, p1], fill=fill, width=width)

def halo_text(dr, xy, text, fnt, fill, halo=(255, 255, 255), w=3):
    x, y = xy
    for dx in range(-w, w+1):
        for dy in range(-w, w+1):
            if dx or dy: dr.text((x+dx, y+dy), text, font=fnt, fill=halo)
    dr.text((x, y), text, font=fnt, fill=fill)

def load():
    d = json.load(open(os.path.join(OUT, 'paths_data.json'), encoding='utf-8'))
    nd = json.load(open(os.path.join(OUT, 'nodes_data.json'), encoding='utf-8'))
    mk = json.load(open(os.path.join(OUT, 'markers.json'), encoding='utf-8'))
    man = json.load(open(os.path.join(ROOT, 'qa/tiles/manifest.json'), encoding='utf-8'))
    # pixel_chain_len per (tile, seg)
    pcl = {}
    for f in sorted(__import__('glob').glob(os.path.join(ROOT, 'qa/tiles/T_*/params.json'))):
        p = json.load(open(f, encoding='utf-8'))
        for s in p['formal_topology']['segments']:
            pcl[(p['tile'], s['seg_id'])] = (s.get('pixel_chain_len') or 0) / 8.0
    return d, nd, mk, man, pcl

def comp_lengths(d, pcl):
    import re
    out = []
    for c in d['components']:
        L = 0.0
        for i in c['idxs']:
            s = d['formal'][i]
            m = re.match(r'(.+):for:(SEG\d+)', s['seg_id'])
            L += pcl.get((m.group(1), m.group(2)), 0) if m else 0
        out.append(L)
    return out

def assign_colors(d, lengths):
    """长度>=300 的片编号上色；相邻（包围盒 40mm 内）尽量不同色。"""
    idx = [i for i, L in enumerate(lengths) if L >= 300]
    idx.sort(key=lambda i: -lengths[i])
    formal = d['formal']
    def bbox_of(ci):
        xs, ys = [], []
        for i in d['components'][ci]['idxs']:
            for x, y in formal[i]['chain']:
                xs.append(x); ys.append(y)
        return (min(xs), min(ys), max(xs), max(ys))
    boxes = {ci: bbox_of(ci) for ci in idx}
    def near(a, b):
        ax1, ay1, ax2, ay2 = boxes[a]; bx1, by1, bx2, by2 = boxes[b]
        return not (ax2 + 40 < bx1 or bx2 + 40 < ax1 or ay2 + 40 < by1 or by2 + 40 < ay1)
    color_of, num_of = {}, {}
    for n, ci in enumerate(idx, 1):
        used = {color_of[o] for o in color_of if near(ci, o)}
        pick = next((c for c in PALETTE if c not in used), PALETTE[(n-1) % len(PALETTE)])
        color_of[ci] = pick; num_of[ci] = n
    return color_of, num_of

def base_image(x_lo, x_hi):
    im = Image.open(os.path.join(ROOT, 'qa/overview.png')).convert('RGB')
    # crop to x range, full height; overview px = x - 25559.06
    px0 = int(x_lo - X0); px1 = int(x_hi - X0)
    crop = im.crop((max(0, px0), 0, min(im.width, px1), im.height))
    crop = crop.resize((int(crop.width * SCALE), int(crop.height * SCALE)), Image.LANCZOS)
    g = crop.convert('L').convert('RGB')
    # 淡化底图：向白 blend
    white = Image.new('RGB', crop.size, (255, 255, 255))
    return Image.blend(g, white, 0.72), crop.width, crop.height

def draw_all(x_lo, x_hi, fname, title, label_nodes=True, path_label_size=46):
    d, nd, mk, man, pcl = load()
    lengths = comp_lengths(d, pcl)
    color_of, num_of = assign_colors(d, lengths)
    formal = d['formal']
    base, W, H = base_image(x_lo, x_hi)
    base = base.convert('RGBA')
    # 坐标换算：本图以 x_lo 为原点
    global X0
    ox = X0
    def PX(x): return (x - x_lo) * SCALE
    def PY(y): return (YTOP - y) * SCALE
    # 用局部换算重写绘图函数
    def pl(dr, pts, fill, width):
        xy = [(PX(x), PY(y)) for x, y in pts]
        if len(xy) >= 2: dr.line(xy, fill=fill, width=width, joint='curve')
    def pld(dr, pts, fill, width, dash=14, gap=10):
        xy = [(PX(x), PY(y)) for x, y in pts]
        for a, b in zip(xy, xy[1:]):
            L = math.hypot(b[0]-a[0], b[1]-a[1])
            if L == 0: continue
            n = int(L // (dash + gap)) + 1
            for i in range(n):
                t0 = i * (dash + gap) / L; t1 = min(1.0, t0 + dash / L)
                p0 = (a[0] + (b[0]-a[0]) * t0, a[1] + (b[1]-a[1]) * t0)
                p1 = (a[0] + (b[0]-a[0]) * t1, a[1] + (b[1]-a[1]) * t1)
                dr.line([p0, p1], fill=fill, width=width)
    dr = ImageDraw.Draw(base, 'RGBA')
    # 块边界 + 块号
    for t in man['tiles']:
        bx1, by1, bx2, by2 = t['bbox_drawing']
        if bx2 < x_lo or bx1 > x_hi: continue
        dr.line([(PX(bx1), PY(by2)), (PX(bx2), PY(by2)), (PX(bx2), PY(by1)), (PX(bx1), PY(by1)), (PX(bx1), PY(by2))],
                fill=(170, 170, 170, 255), width=2)
        dr.text((PX(bx1) + 6, PY(by2) + 6), t['tile_id'], font=font(FONT_R, 26), fill=(120, 120, 120, 255))
    # 小片与碎段先画（垫底）
    comp_of_seg = {}
    for ci, c in enumerate(d['components']):
        for i in c['idxs']: comp_of_seg[i] = ci
    for i, s in enumerate(formal):
        ci = comp_of_seg[i]
        if ci in color_of: continue
        L = lengths[ci]
        col = '#90A4AE' if L >= 50 else '#CFD8DC'
        wd = 5 if L >= 50 else 4
        for run in split_runs(s['chain']):
            pl(dr, run, col, wd)
    # 候选补充（灰虚线）
    for s in d['candidate_only']:
        for run in split_runs(s['chain']):
            pld(dr, run, '#78909C', 5)
    # 编号主路径
    for ci, col in color_of.items():
        for i in d['components'][ci]['idxs']:
            for run in split_runs(formal[i]['chain']):
                pl(dr, run, col, 9)
    # 路径编号：放在该片最长段中点；超界或与已放文字重叠时换位置放，实在放不下就不写字
    placed = []
    def overlaps(box):
        x1, y1, x2, y2 = box
        for b in placed:
            ox = max(0, min(x2, b[2]) - max(x1, b[0])); oy = max(0, min(y2, b[3]) - max(y1, b[1]))
            if ox * oy > 0.25 * (x2-x1) * (y2-y1): return True
        return False
    def place_text(px, py, text, fnt, fill, th):
        """在 (px,py) 右侧/左侧/下方三处试放，挑第一个不超界不重叠的；都放不下返回 False。"""
        tw = dr.textlength(text, font=fnt)
        for bx, by in ((px, py), (px - tw - 8, py), (px, py + th + 8)):
            if bx < 2 or by < 96 or bx + tw > W - 2 or by + th > H - 2: continue
            if overlaps((bx, by, bx+tw, by+th)): continue
            halo_text(dr, (bx, by), text, fnt, fill)
            placed.append((bx, by, bx+tw, by+th))
            return True
        return False
    fnum = font(FONT_B, path_label_size)
    for ci, col in color_of.items():
        # 最长段
        best, bestL = None, -1
        for i in d['components'][ci]['idxs']:
            s = formal[i]
            import re
            m = re.match(r'(.+):for:(SEG\d+)', s['seg_id'])
            L = pcl.get((m.group(1), m.group(2)), 0) if m else 0
            if L > bestL: bestL, best = L, s
        if best is None: continue
        mid = best['chain'][len(best['chain']) // 2]
        txt = '路径%d' % num_of[ci]
        if num_of[ci] == 1:
            txt += '（边框线？）'
        if x_lo - 50 <= mid[0] <= x_hi + 50:
            if not place_text(PX(mid[0]), PY(mid[1]) - path_label_size/2, txt, fnum, col, path_label_size):
                # 备选位置：片包围盒中心、第一段中点
                xs, ys = [], []
                for i in d['components'][ci]['idxs']:
                    for x, y in formal[i]['chain']:
                        xs.append(x); ys.append(y)
                cxb, cyb = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                if not place_text(PX(cxb), PY(cyb) - path_label_size/2, txt, fnum, col, path_label_size):
                    s0 = formal[d['components'][ci]['idxs'][0]]
                    m0 = s0['chain'][len(s0['chain']) // 2]
                    place_text(PX(m0[0]), PY(m0[1]) - path_label_size/2, txt, fnum, col, path_label_size)
    # 节点标注（同名节点跨块重复观测去重：25mm 内同名只标一次，优先带功能名的）
    def good_fn(fn):
        return bool(fn) and fn != '未识别' and len(set(fn)) > 1
    if label_nodes:
        flab = font(FONT_B, 40)
        seen_lab = []
        def dup_lab(lab, x, y):
            for lab0, x0, y0 in seen_lab:
                if lab0 == lab and math.hypot(x - x0, y - y0) <= 25:
                    return True
            return False
        # 连接器：IP号 + 功能名（有则标）；带功能名的先画
        conns_sorted = sorted(nd['connectors'], key=lambda c: (0 if good_fn(c.get('function_name')) else 1))
        for c in conns_sorted:
            if not c['bbox']: continue
            cx = (c['bbox'][0] + c['bbox'][2]) / 2; cy = (c['bbox'][1] + c['bbox'][3]) / 2
            if not (x_lo <= cx <= x_hi): continue
            if dup_lab(c['label'], cx, cy): continue
            seen_lab.append((c['label'], cx, cy))
            r = 12
            dr.ellipse([PX(cx)-r, PY(cy)-r, PX(cx)+r, PY(cy)+r], outline='#0D47A1', width=4, fill=(255, 255, 255, 255))
            txt = c['label']
            if good_fn(c.get('function_name')):
                txt += ' ' + c['function_name']
            place_text(PX(cx) + 16, PY(cy) - 20, txt, flab, '#0D47A1', 40)
        # 分支节点（度数>=3 且有实名）
        nodes = nd['nodes']
        for n in nodes:
            if n['degree'] < 3: continue
            lab = n['label']
            if not lab or lab == '未识别': continue
            x, y = n['xy']
            if not (x_lo <= x <= x_hi): continue
            if dup_lab(lab, x, y): continue
            seen_lab.append((lab, x, y))
            r = 10
            dr.ellipse([PX(x)-r, PY(y)-r, PX(x)+r, PY(y)+r], outline='#2E7D32', width=4, fill=(255, 255, 255, 255))
            place_text(PX(x) + 14, PY(y) - 20, lab, flab, '#2E7D32', 40)
    # 标记：疑似断开（品红菱形）与块内断头簇（橙圈）
    fmk = font(FONT_B, 38)
    for gx, gy, gap in mk['gap_locations']:
        if not (x_lo <= gx <= x_hi): continue
        px, py = PX(gx), PY(gy)
        r = 22
        dr.polygon([(px, py-r), (px+r, py), (px, py+r), (px-r, py)], outline='#E91E63', width=5)
        txt = '疑似断开约%.0fmm' % gap
        place_text(px + 28, py - 19, txt, fmk, '#E91E63', 38)
    # 断头聚类（60mm 内算一处）
    pts = [tuple(p) for p, _ in mk['interior_dangling']]
    clusters = []
    for p in pts:
        for cl in clusters:
            if any(math.hypot(p[0]-q[0], p[1]-q[1]) <= 60 for q in cl):
                cl.append(p); break
        else:
            clusters.append([p])
    for cl in clusters:
        cx = sum(p[0] for p in cl) / len(cl); cy = sum(p[1] for p in cl) / len(cl)
        if not (x_lo <= cx <= x_hi): continue
        px, py = PX(cx), PY(cy)
        dr.ellipse([px-20, py-20, px+20, py+20], outline='#F57C00', width=5)
        txt = '断头×%d' % len(cl)
        place_text(px + 26, py - 19, txt, fmk, '#E65100', 38)
    # 图例（右上空白处）
    flg = font(FONT_B, 34)
    flgb = font(FONT_B, 38)
    lx, ly = W - 1020, 110
    lw, lh = 990, 430
    dr.rectangle([lx, ly, lx + lw, ly + lh], fill=(255, 255, 255, 225), outline=(120, 120, 120, 255), width=2)
    dr.text((lx + 20, ly + 12), '图例', font=flgb, fill=(0, 0, 0, 255))
    items = [
        ('line', '#D32F2F', '彩色粗线 = 编号主路径（≥300mm，共11条）'),
        ('line', '#90A4AE', '灰线 = 小段 / 碎段（未编号）'),
        ('dash', '#78909C', '灰虚线 = 候选补充（正式拓扑没有的）'),
        ('dia', '#E91E63', '品红菱形 = 疑似断开（两片端点差4~12mm）'),
        ('circ', '#F57C00', '橙圈 = 块内断头簇（×N 为端点数）'),
        ('node', '#0D47A1', '蓝圈 = 连接器（IP号 + 功能名）'),
        ('node', '#2E7D32', '绿圈 = 分支节点（N号，度数≥3）'),
    ]
    yy = ly + 66
    for kind, col, txt in items:
        if kind == 'line':
            dr.line([(lx + 24, yy + 16), (lx + 84, yy + 16)], fill=col, width=8)
        elif kind == 'dash':
            for k in range(3):
                dr.line([(lx + 24 + k * 22, yy + 16), (lx + 38 + k * 22, yy + 16)], fill=col, width=6)
        elif kind == 'dia':
            dr.polygon([(lx + 54, yy + 2), (lx + 68, yy + 16), (lx + 54, yy + 30), (lx + 40, yy + 16)], outline=col, width=4)
        elif kind == 'circ':
            dr.ellipse([lx + 40, yy + 2, lx + 68, yy + 30], outline=col, width=4)
        elif kind == 'node':
            dr.ellipse([lx + 42, yy + 4, lx + 66, yy + 28], outline=col, width=4, fill=(255, 255, 255, 255))
        dr.text((lx + 100, yy), txt, font=flg, fill=(0, 0, 0, 255))
        yy += 50
    # 标题条
    dr2 = ImageDraw.Draw(base, 'RGBA')
    dr2.rectangle([0, 0, W, 92], fill=(255, 255, 255, 235))
    dr2.text((20, 18), title, font=font(FONT_B, 44), fill=(0, 0, 0, 255))
    base.save(os.path.join(OUT, fname))
    print('saved', fname, base.size)
    return {'n_paths': len(color_of), 'lengths': [round(lengths[ci], 1) for ci in sorted(color_of, key=lambda c: num_of[c])],
            'gap_locations': len(mk['gap_locations']), 'dangling_clusters': len(clusters),
            'dangling_interior': len(pts)}

if __name__ == '__main__':
    import glob as _g
    # 总览
    r = draw_all(25559.06, 30669.06, 'whole_overview.png',
                 '整图路径核对图（65块 round 6 正式拓扑连通片）20261208', label_nodes=False)
    print('overview:', r)
    strips = [(25559.06, 26839.06, 'A'), (26839.06, 28119.06, 'B'),
              (28119.06, 29399.06, 'C'), (29399.06, 30669.06, 'D')]
    for lo, hi, tag in strips:
        rr = draw_all(lo, hi, 'whole_zone_%s.png' % tag,
                      '分区%s（x %.0f–%.0f）路径核对放大图 20261208' % (tag, lo, hi))
        print('zone', tag, rr)
