#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T_r03_c04 v6 验收图上核对：把机器检出画在原图上，与冻真值逐项对照。
只读 params.json / truth / metrics，不改识别代码。输出到 visual_check_20261208/。
坐标：px = (x-26910)*8, py = (474-y)*8；机器段画实际 path_px 折线。
"""
import sys, json, math, os
sys.path.insert(0, '/home/hatch/workspace/.pylibs')
from PIL import Image, ImageDraw, ImageFont

BASE = '/home/hatch/workspace/harness_2d_reverse'
OUT = os.path.join(BASE, 'qa/work_acceptance_r03c04/visual_check_20261208')
os.makedirs(OUT, exist_ok=True)

FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

BBOX = (26910.0, 174.0, 27310.0, 474.0)
PPU = 8.0

def d2p(x, y):
    return ((x - BBOX[0]) * PPU, (BBOX[3] - y) * PPU)

truth = json.load(open(os.path.join(BASE, 'code/truth_T_r03_c04.json')))
params = json.load(open(os.path.join(BASE, 'qa/work_acceptance_r03c04/kaggle_output_v6/qa/tiles/T_r03_c04/params.json')))
metrics = json.load(open(os.path.join(BASE, 'qa/work_acceptance_r03c04/kaggle_output_v6/qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json')))
fm = metrics['formal']

ft = params['formal_topology']
mnodes = {n['machine_id']: n for n in ft['nodes']}
segs = {s['seg_id']: s for s in ft['segments']}
tnodes = {n['label']: n for n in truth['nodes']}
pos_pairs = fm['node_pairs_position']      # truth label -> machine id
complete = fm['node_pairs_complete']       # truth label -> machine id (TP)
missed_nodes = set(fm['errors']['missed_truth_nodes'])
extra_nodes = set(fm['errors']['extra_machine_nodes'])
wrong_route = {w['seg_id']: w for w in fm['errors']['wrong_route_edges']}
missed_edges = set(fm['errors']['missed_comparable_edges'])

# ---- 节点定性 ----
# TP: complete 里的 11 个；FN: missed 2 个；FP: extra 13 个
node_rows = []  # (sort_key, num, truth_label, machine_id, verdict, reason)
for lab, mid in complete.items():
    t = tnodes[lab]
    node_rows.append(((t['y'], t['x']), lab, mid, 'TP', '位置、类型、名字都对上'))
for lab in sorted(missed_nodes):
    t = tnodes[lab]
    if lab == 'N15':
        reason = '位置找对了（ND007），但认成连接器端口、标成IP81，类型错，算漏检'
    elif lab == 'IP53':
        reason = '机器把IP53标在ND023，偏了约30，超容差25，没对上，算漏检'
    else:
        reason = '漏检'
    node_rows.append(((t['y'], t['x']), lab, pos_pairs.get(lab), 'FN', reason))
for mid in sorted(extra_nodes):
    m = mnodes[mid]
    x, y = m['drawing_xy']
    if mid == 'ND023':
        reason = '标成IP53，但位置偏了约30（真IP53在东边），超容差25，算多检'
        verdict = 'FP'
    else:
        reason = '框边上线头：图上真有线头，但真值没把它算节点，评价按多检算'
        verdict = 'FP-EDGE'
    node_rows.append(((y, x), '—', mid, verdict, reason))
node_rows.sort(key=lambda r: (r[0][0], r[0][1]))
for i, r in enumerate(node_rows, 1):
    r = list(r); r.insert(1, 'N%02d' % i); node_rows[i-1] = tuple(r)
# node_rows: (sort, num, truth_label, machine_id, verdict, reason)
n_tp = sum(1 for r in node_rows if r[4] == 'TP')
n_fn = sum(1 for r in node_rows if r[4] == 'FN')
n_fp = sum(1 for r in node_rows if r[4] in ('FP', 'FP-EDGE'))
assert (n_tp, n_fn, n_fp) == (11, 2, 13), (n_tp, n_fn, n_fp)

# ---- 边定性 ----
truth_edge_set = {}
comparable = []
for e in truth['edges']:
    if e['a'] in pos_pairs and e['b'] in pos_pairs:
        comparable.append(e)
        truth_edge_set[tuple(sorted((pos_pairs[e['a']], pos_pairs[e['b']])))] = e
assert len(comparable) == 7, len(comparable)

def seg_truth_labels(s):
    out = []
    for mid in s['end_nodes']:
        lab = None
        for tl, m in pos_pairs.items():
            if m == mid:
                lab = tl; break
        out.append(lab or mid)
    return out

edge_rows = []  # (seg_id, verdict, truth_pair, machine_pair, reason)
for sid in sorted(segs):
    s = segs[sid]
    pair = tuple(sorted(s['end_nodes']))
    te = truth_edge_set.get(pair)
    labs = seg_truth_labels(s)
    if sid in wrong_route:
        w = wrong_route[sid]
        edge_rows.append((sid, 'FP-ROUTE', (w['truth_edge']), ' / '.join(labs),
                          '端点对得上真值%s，但实际走向先绕到%s再过去，算错连' % (w['truth_edge'], w['passes'])))
    elif te is not None:
        edge_rows.append((sid, 'TP', te['a'] + '→' + te['b'], ' / '.join(labs),
                          '两端都对上，走向不经过别的真值点' + ('；但长度认错（见长度项）' if sid == 'SEG014' else '')))
    else:
        ends = s['end_nodes']
        e_kind = [mnodes[m]['kind'] for m in ends]
        if 'E' in e_kind:
            edge_rows.append((sid, 'FP-EDGE', '—', ' / '.join(labs), '走到框外边界的线，端点在框外，真值不计分，评价按错连算'))
        elif set(ends) <= set(pos_pairs.values()):
            edge_rows.append((sid, 'FP-SKIP', '—', ' / '.join(labs), '沿主干走但跳过了中间的段上点（IPS/卡扣），直连两端，评价按错连算'))
        else:
            edge_rows.append((sid, 'FP', '—', ' / '.join(labs), '一端是错标的节点，整条边不成立'))
for _me in sorted(missed_edges):
    a, b = _me.split('-')
    edge_rows.append(('—', 'FN', a + '→' + b, '—', '真值有这条边，机器没连出来（SEG012绕道了）'))
e_tp = sum(1 for r in edge_rows if r[1] == 'TP')
e_fp = sum(1 for r in edge_rows if r[1].startswith('FP'))
e_fn = sum(1 for r in edge_rows if r[1] == 'FN')
assert (e_tp, e_fp, e_fn) == (6, 16, 1), (e_tp, e_fp, e_fn)

# ---- 段上点（真值有，机器只记位置没切段）----
onseg_truth = {n['label']: n for n in truth['nodes'] if n['type'] == 'on_segment_pending'}
onseg_draw = []
seen = set()
for o in ft['on_segment']:
    if o['label'] not in onseg_truth:
        continue
    key = (o['label'], o['cx'], o['cy'])
    dup = o['label'] in seen
    seen.add(o['label'])
    onseg_draw.append((o['label'], o['cx'], o['cy'], dup))

# ---- 真值路径灰虚线（经段上点的主干）----
truth_paths = [
    (['N15', 'IPS26', 'IPS27', 'C30', 'C15', 'N49'], '真值主干：N15→N49经IPS26/IPS27/C30/C15'),
    (['N25', 'C40', 'N40'], '真值：N25→N40经C40'),
    (['N40', 'C41', 'N26'], '真值：N40→N26经C41'),
    (['N26', 'IP53'], '真值：N26→IP53'),
]

GREEN = (16, 140, 16); RED = (200, 30, 30); ORANGE = (220, 120, 0)
YELLOW = (210, 175, 0); BLUE = (20, 90, 200); GREY = (120, 120, 120)
WHITE = (255, 255, 255); BLACK = (0, 0, 0)

def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)

BOUNDS = (3200, 2400)

def text_halo(d, xy, s, fnt, fill, halo=WHITE, w=3):
    x, y = xy
    # 夹在图内：量出文字宽高再限位，避免贴边被裁
    bb = d.textbbox((0, 0), s, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x = max(8, min(x, BOUNDS[0] - tw - 8))
    y = max(8, min(y, BOUNDS[1] - th - 8))
    for dx in range(-w, w+1):
        for dy in range(-w, w+1):
            if dx*dx + dy*dy <= w*w:
                d.text((x+dx, y+dy), s, font=fnt, fill=halo)
    d.text((x, y), s, font=fnt, fill=fill)

def dashed_line(d, pts, fill, width, dash=26, gap=16):
    for i in range(len(pts)-1):
        (x1, y1), (x2, y2) = pts[i], pts[i+1]
        L = math.hypot(x2-x1, y2-y1)
        if L == 0:
            continue
        n = int(L // (dash+gap)) + 1
        for k in range(n):
            t0 = k*(dash+gap)/L; t1 = min(1.0, t0 + dash/L)
            if t1 <= t0:
                continue
            d.line([(x1+(x2-x1)*t0, y1+(y2-y1)*t0), (x1+(x2-x1)*t1, y1+(y2-y1)*t1)],
                   fill=fill, width=width)

def draw_overlay(base_img):
    img = base_img.convert('RGB').copy()
    d = ImageDraw.Draw(img)
    # 真值路径灰虚线
    for labels, _note in truth_paths:
        pts = [d2p(tnodes[l]['x'], tnodes[l]['y']) for l in labels]
        dashed_line(d, pts, GREY, 7)
    # 机器边：实际 path_px 折线
    for sid, verdict, _tp, _mp, _rs in edge_rows:
        if sid == '—':
            continue
        s = segs[sid]
        pts = [(float(px), float(py)) for px, py in s['path_px']]
        if verdict == 'TP':
            d.line(pts, fill=GREEN, width=13, joint='curve')
        elif verdict in ('FP', 'FP-ROUTE', 'FP-SKIP'):
            d.line(pts, fill=RED, width=13, joint='curve')
        else:  # FP-EDGE
            dashed_line(d, pts, ORANGE, 11)
    # 漏边 N40→IP38：黄虚线，沿真值直连（与SEG012红线平行偏移12px以便区分）
    a = d2p(tnodes['N40']['x'], tnodes['N40']['y']); b = d2p(tnodes['IP38']['x'], tnodes['IP38']['y'])
    off = (a[0]+10, a[1]+14); off2 = (b[0]+10, b[1]+14)
    dashed_line(d, [off, off2], YELLOW, 12)
    # 段上点蓝菱形
    for lab, cx, cy, dup in onseg_draw:
        r = 26
        d.polygon([(cx, cy-r), (cx+r, cy), (cx, cy+r), (cx-r, cy)], outline=BLUE, width=6)
    # 节点圈
    for _s, num, tlab, mid, verdict, _rs in node_rows:
        if mid and mid in mnodes:
            x, y = mnodes[mid]['drawing_xy']
        else:
            x, y = tnodes[tlab]['x'], tnodes[tlab]['y']
        px, py = d2p(x, y)
        if verdict == 'TP':
            d.ellipse([px-36, py-36, px+36, py+36], outline=GREEN, width=10)
        elif verdict == 'FN':
            d.ellipse([px-52, py-52, px+52, py+52], outline=YELLOW, width=12)
            d.ellipse([px-40, py-40, px+40, py+40], outline=YELLOW, width=5)
        elif verdict == 'FP':
            d.ellipse([px-36, py-36, px+36, py+36], outline=RED, width=10)
            d.line([px-24, py-24, px+24, py+24], fill=RED, width=8)
            d.line([px-24, py+24, px+24, py-24], fill=RED, width=8)
        else:  # FP-EDGE
            d.ellipse([px-30, py-30, px+30, py+30], outline=ORANGE, width=8)
    return img, d

# ---- 文字标注（编号+短说明）----
# 手动微调：节点标签偏移 (dx, dy)，避免压住主干线
LABEL_OFF = {
    'N15': (60, 70), 'IP53': (-620, -140), 'N49': (30, -110), 'N25': (30, -110),
    'N40': (-330, -40), 'N26': (-330, 30), 'N50': (40, -110), 'IP35B': (40, -100),
    'IP38': (40, -100), 'IP20': (40, -110), 'IP37': (-200, -110), 'IP55': (60, -110),
    'IP34': (40, -100), 'ND023': (-500, -279), 'ND001': (40, 0), 'ND002': (40, 0),
    'ND003': (420, 40), 'ND004': (60, 273), 'ND005': (40, 22), 'ND006': (30, 40),
    'ND008': (30, 95), 'ND009': (30, 40), 'ND012': (30, 95), 'ND013': (30, 40),
    'ND017': (60, 130), 'ND025': (-260, -60),
}
# 扇形区太挤的框边线头只标编号，意思见核对表
NUMBER_ONLY = {'ND001', 'ND002', 'ND005', 'ND006', 'ND008', 'ND009', 'ND012', 'ND013', 'ND017'}
def node_label_xy(num, tlab, mid):
    if mid and mid in mnodes:
        x, y = mnodes[mid]['drawing_xy']
    else:
        x, y = tnodes[tlab]['x'], tnodes[tlab]['y']
    px, py = d2p(x, y)
    # 先按真值名找偏移（TP/FN 节点），没有再按机器号找（多检节点）
    key = tlab if tlab in LABEL_OFF else (mid if mid else tlab)
    dx, dy = LABEL_OFF.get(key, (40, -100))
    return px, py, dx, dy

def short_node_text(num, tlab, mid, verdict):
    if verdict == 'TP':
        return '%s ✓%s' % (num, tlab)
    if verdict == 'FN':
        return '%s ✗漏 %s' % (num, tlab)
    if verdict == 'FP' and mid == 'ND023':
        return '%s ✗多检 %s' % (num, mid)
    if mid in NUMBER_ONLY:
        return num
    return '%s 框边线头' % num

def annotate(d, scale=1.0):
    f1 = font(int(44*scale), bold=True)
    f2 = font(int(38*scale), bold=True)
    # 节点短标签
    for _s, num, tlab, mid, verdict, _rs in node_rows:
        px, py, dx, dy = node_label_xy(num, tlab, mid)
        col = GREEN if verdict == 'TP' else (YELLOW if verdict == 'FN' else (RED if verdict == 'FP' else ORANGE))
        text_halo(d, (px+dx*scale, py+dy*scale), short_node_text(num, tlab, mid, verdict), f1, col)
    # 段上点标签（重复出现的 IPS27 移到表外空处，避免压在表上；C40 标在菱形右方）
    ONSEG_OFF = {'C40': (72, 90)}
    for lab, cx, cy, dup in onseg_draw:
        t = lab + ('（重复出现）' if dup else '')
        ox, oy = (200, -40) if (dup and lab == 'IPS27') else ONSEG_OFF.get(lab, (34, -70))
        text_halo(d, (cx+ox*scale, cy+oy*scale), '◇' + t, f2, BLUE)
    # 扇形区共用说明（北沿 N21–N26 与西沿 N20 只标编号）
    text_halo(d, (60*scale, 330*scale), '北沿框边线头 N21–N26、西沿 N20 只标编号', f2, ORANGE)
    # 边中点短标签
    edge_mid_text = {
        'SEG009': ('✓40', GREEN, (-230, 80)),
        'SEG014': ('✓边对，长度60认成09', RED, (-805, 0)),
        'SEG016': ('✓190', GREEN, (0, 80)), 'SEG017': ('✓190', GREEN, (60, 70)),
        'SEG018': ('✓', GREEN, (60, 0)),
        'SEG019': ('✗跳过IPS26/27、C30、C15直连', RED, (0, 60)),
        'SEG020': ('✗跳过C40', RED, (70, -50)),
        'SEG021': ('✗跳过C41', RED, (-279, 48)),
    }
    # 位置写死的边标签（中点附近太挤）
    edge_free_text = {
        'SEG012': ('✗绕道IP35B，错连', RED, (2280, 540)),
        'SEG013': ('✗一端是错标的IP53', RED, (2700, 790)),
    }
    for sid, verdict, _tp, _mp, _rs in edge_rows:
        if sid in edge_free_text:
            t, col, (fx, fy) = edge_free_text[sid]
            text_halo(d, (fx*scale, fy*scale), t, f2, col)
    for sid, verdict, _tp, _mp, _rs in edge_rows:
        if sid not in edge_mid_text:
            continue
        s = segs[sid]
        pts = s['path_px']
        mx = sum(p[0] for p in pts)/len(pts); my = sum(p[1] for p in pts)/len(pts)
        t, col, (dx, dy) = edge_mid_text[sid]
        text_halo(d, (mx+dx*scale, my+dy*scale), t, f2, col)
    # 漏边标签
    text_halo(d, (2350*scale, 720*scale), '✗漏边 N40→IP38：真值直连，机器绕道了', f2, YELLOW)

def fit_font(text, max_w, start, bold=True):
    s = start
    while s > 20 and ImageDraw.Draw(Image.new('RGB', (10, 10))).textbbox((0, 0), text, font=font(s, bold))[2] > max_w:
        s -= 2
    return font(s, bold)

def header_strip(img, title, sub, legend, w=3200, h=300):
    strip = Image.new('RGB', (w, h), WHITE)
    d = ImageDraw.Draw(strip)
    d.text((40, 18), title, font=fit_font(title, w-80, 64), fill=BLACK)
    d.text((40, 100), sub, font=fit_font(sub, w-80, 40, bold=False), fill=BLACK)
    if legend:
        d.text((40, 165), legend, font=fit_font(legend, w-80, 36, bold=False), fill=(60, 60, 60))
    d.line([(0, h-4), (w, h-4)], fill=BLACK, width=4)
    out = Image.new('RGB', (w, h + img.height), WHITE)
    out.paste(strip, (0, 0)); out.paste(img, (0, h))
    return out

base = Image.open(os.path.join(BASE, 'qa/tiles/T_r03_c04/T_r03_c04_full_8px.png'))
BOUNDS = base.size
ov, d = draw_overlay(base)
annotate(d)
full = header_strip(
    ov,
    'T_r03_c04 独立验收 v6 —— 图上核对（原图叠加）',
    'Kaggle v6 2026-12-07 23:27 跑完 ｜ 冻真值 28节点/26边 ｜ 正式拓扑：节点 P 0.458 / R 0.846（对上11、漏2） 边对上6/7可比 ｜ 长度 17/18 编号 19/19',
    '绿✓=对上  红✗=错连/错检  橙=框边线头（图上有线、真值不算节点）  黄=漏检  蓝◇=段上点（真值有、机器只记位置没切段）  灰虚线=真值路径',
)
full.save(os.path.join(OUT, 'check_full.png'))
full.resize((1600, int(full.height*1600/full.width))).save(os.path.join(OUT, 'check_full_small.jpg'), quality=90)

# ---- 放大裁切：西半（N15扇形+主干西段+N50）与东半（N40/N26/IP53/IP38）----
for name, box in [('check_west', (0, 0, 1750, 2050)), ('check_east', (1700, 0, 3200, 2050))]:
    ov2, d2 = draw_overlay(base)
    annotate(d2)
    crop = ov2.crop(box)
    crop = header_strip(
        crop,
        'v6 核对放大图（%s）' % ('西半：N15扇形 + 主干西段 + N50' if name == 'check_west' else '东半：N40 / N26 / IP53 / IP38'),
        '与总图同一套编号，见核对表  ｜ 绿✓=对上  红✗=错连/错检  橙=框边线头  黄=漏检  蓝◇=段上点  灰虚线=真值路径',
        '',
        w=crop.width, h=210,
    )
    crop.save(os.path.join(OUT, name + '.png'))
    crop.resize((1500, int(crop.height*1500/crop.width))).save(os.path.join(OUT, name + '_small.jpg'), quality=90)

# ---- 核对表（数据）----
table = {'nodes': [], 'edges': [], 'onseg': [], 'other': []}
for _s, num, tlab, mid, verdict, reason in node_rows:
    if tlab == '—':
        truth_s = '真值没有这个节点'
    else:
        t = tnodes[tlab]
        truth_s = '%s（%s，%d,%d）' % (tlab, {'branch': '分支点', 'terminal': '连接器端头', 'on_segment_pending': '段上点', 'boundary': '框边点'}.get(t['type'], t['type']), t['x'], t['y'])
    m = mnodes.get(mid) if mid else None
    if verdict == 'TP':
        m_s = '%s（%s，%.0f,%.0f）' % (mid, m['type'], m['drawing_xy'][0], m['drawing_xy'][1])
        c = '✓ 对上'
    elif verdict == 'FN':
        m_s = ('%s（标成IP81，%.0f,%.0f）' % (mid, m['drawing_xy'][0], m['drawing_xy'][1])) if mid and m else '没检出'
        c = '✗ 漏检'
    else:
        m_s = '%s（%s，%.0f,%.0f）' % (mid, m['type'], m['drawing_xy'][0], m['drawing_xy'][1])
        c = '✗ 多检' if verdict == 'FP' else '△ 框边线头（多检）'
    table['nodes'].append((num, tlab, truth_s, m_s, c + '：' + reason))
for sid, verdict, tp, mp, reason in edge_rows:
    if sid == '—':
        table['edges'].append(('E—', '—', tp, '没连出来', '✗ 漏边：' + reason))
        continue
    s = segs[sid]
    ln = s.get('length_candidate_value')
    ln_s = ('长度候选 %s' % ln) if ln else '无长度'
    if verdict == 'TP':
        c = '✓ 对上'
    elif verdict == 'FP-ROUTE':
        c = '✗ 错连（绕道）'
    elif verdict == 'FP-SKIP':
        c = '✗ 错连（跳过中间点）'
    elif verdict == 'FP-EDGE':
        c = '△ 走到框外（错连）'
    else:
        c = '✗ 错连'
    table['edges'].append((sid, sid, tp, mp + '；' + ln_s, c + '：' + reason))
for lab, cx, cy, dup in onseg_draw:
    t = onseg_truth[lab]
    table['onseg'].append((lab, lab, '真值段上点（%d,%d）' % (t['x'], t['y']),
                            '机器记在像素（%.0f,%.0f）%s' % (cx, cy, '，同一编号出现两次' if dup else ''),
                            '△ 只记位置、没切段：正式拓扑不切段（R41），不计入节点分数'))
table['other'].append(('长度', '—', '图面共18处段长标注', '认出17处，漏了“60”；N26→IP20那段把60认成09', '长度认出 17/18；绑对 4/7'))
table['other'].append(('编号', '—', '真值19个节点编号', 'OCR认出19/19，绑对16个', '编号认出 19/19'))

json.dump({'node_rows': [[r[1], r[2], r[3], r[4], r[5]] for r in node_rows],
           'edge_rows': edge_rows,
           'table': table},
          open(os.path.join(OUT, 'check_table_data.json'), 'w'), ensure_ascii=False, indent=1)
print('nodes TP/FN/FP:', n_tp, n_fn, n_fp)
print('edges TP/FP/FN:', e_tp, e_fp, e_fn)
print('onseg drawn:', len(onseg_draw))
print('OK')
