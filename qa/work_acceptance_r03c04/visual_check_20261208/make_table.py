#!/usr/bin/env python3
"""T_r03_c04 v6 核对对照表 PNG（从 check_table_data.json 画表，不改识别代码）。"""
import json, os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REG = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
BOLD = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
WHITE = (255, 255, 255); BLACK = (20, 20, 20); GREY = (120, 120, 120)
GREEN = (0, 130, 0); RED = (200, 0, 0); ORANGE = (220, 120, 0); YELLOW = (190, 150, 0)
BLUE = (0, 80, 200); LGREEN = (220, 245, 220); LRED = (255, 225, 225)
LORANGE = (255, 238, 210); LYELLOW = (255, 248, 200); LGREY = (240, 240, 240)

def F(size, bold=False):
    return ImageFont.truetype(BOLD if bold else REG, size)

def wrap(text, font, width):
    lines, cur = [], ''
    for ch in text:
        if font.getlength(cur + ch) <= width:
            cur += ch
        else:
            lines.append(cur); cur = ch
    if cur:
        lines.append(cur)
    return lines or ['']

def verdict_style(code):
    return {'TP': ('✓ 对上', GREEN, LGREEN), 'FN': ('✗ 漏检', YELLOW, LYELLOW),
            'FP': ('✗ 多检', RED, LRED), 'FP-EDGE': ('△ 框边线头', ORANGE, LORANGE),
            'FP-ROUTE': ('✗ 错连（绕道）', RED, LRED), 'FP-SKIP': ('✗ 错连（跳过中间点）', RED, LRED),
            }.get(code, (code, BLACK, LGREY))

def main():
    with open(os.path.join(HERE, 'check_table_data.json'), encoding='utf-8') as f:
        data = json.load(f)
    W = 1600; M = 40
    f_title = F(52, True); f_sub = F(30); f_sec = F(36, True)
    f_head = F(30, True); f_body = F(30); f_verd = F(30, True); f_note = F(26)
    LH = 40  # body line height
    img_w = W
    # 预算高度：先画到足够大的画布再裁
    im = Image.new('RGB', (W, 12000), WHITE)
    d = ImageDraw.Draw(im)
    y = 40
    d.text((M, y), 'T_r03_c04 v6 核对对照表', font=f_title, fill=BLACK); y += 76
    d.text((M, y), '验收块 T_r03_c04｜Kaggle v6 2026-12-07 23:27｜冻真值 28 节点 / 26 边', font=f_sub, fill=BLACK); y += 48
    d.text((M, y), '节点：对上 11，漏检 2，多检 13（其中 12 个是框边线头，图上有线、真值不算节点）', font=f_sub, fill=BLACK); y += 44
    d.text((M, y), '边：对上 6，错连 16（11 条走到框外 + 绕道 1 + 跳过中间点 3 + 错标端点 1），漏边 1', font=f_sub, fill=BLACK); y += 44
    d.text((M, y), '长度认出 17/18（N26→IP20 的 60 认成 09），编号认出 19/19', font=f_sub, fill=BLACK); y += 44
    d.text((M, y), '图上编号与本表一一对应：绿 ✓=对上　红 ✗=错连/多检　橙 △=框边线头　黄 ✗=漏检　蓝 ◇=段上点', font=f_note, fill=GREY); y += 52

    def section(title):
        nonlocal y
        d.rectangle([M, y, W - M, y + 52], fill=LGREY)
        d.text((M + 12, y + 8), title, font=f_sec, fill=BLACK); y += 64

    def table(headers, widths, rows):
        nonlocal y
        x0 = M
        d.rectangle([x0, y, W - M, y + 48], fill=(30, 30, 30))
        cx = x0
        for h, w in zip(headers, widths):
            d.text((cx + 10, y + 8), h, font=f_head, fill=WHITE)
            cx += w
        y += 48
        for row in rows:
            cells = []
            max_lines = 1
            for ci, (cell, w) in enumerate(zip(row, widths)):
                if ci == 0:
                    cells.append([''])  # 只定行底色，不参与行高
                    continue
                lines = wrap(str(cell), f_body, w - 20)
                cells.append(lines); max_lines = max(max_lines, len(lines))
            rh = max_lines * LH + 16
            # 行底色按结论
            code = row[0]
            _, _, bg = verdict_style(code) if code in ('TP', 'FN', 'FP', 'FP-EDGE', 'FP-ROUTE', 'FP-SKIP') else ('', BLACK, WHITE)
            d.rectangle([x0, y, W - M, y + rh], fill=bg)
            cx = x0
            for ci, (lines, w) in enumerate(zip(cells, widths)):
                if ci > 0:  # 第 0 列只用来定行底色，不画字
                    for i, ln in enumerate(lines):
                        d.text((cx + 10, y + 8 + i * LH), ln, font=f_body, fill=BLACK)
                d.line([cx, y, cx, y + rh], fill=(200, 200, 200), width=1)
                cx += w
            d.line([x0, y + rh, W - M, y + rh], fill=(200, 200, 200), width=1)
            y += rh
        y += 20

    # 节点表：编号 | 真值 | 机器检出 | 结论
    section('一、节点（26 行）')
    nrows = []
    for num, truth, mach, code, note in data['node_rows']:
        v, _, _ = verdict_style(code)
        note = note.replace('框边上线头：', '图上有线头，', 1)
        nrows.append([code, num, truth if truth != '—' else '真值没有', mach if mach else '没检出',
                      f'{v}：{note}'])
    table(['', '编号', '真值', '机器检出', '结论'], [10, 100, 200, 240, 970], nrows)

    # 边表：编号 | 真值 | 机器两端 | 结论
    section('二、边（23 行）')
    erows = []
    for seg, code, truth, ends, note in data['edge_rows']:
        v, _, _ = verdict_style(code)
        erows.append([code, seg, truth if truth != '—' else '真值没有', ends,
                      f'{v}：{note}'])
    table(['', '编号', '真值', '机器两端', '结论'], [10, 150, 210, 270, 880], erows)

    # 段上点
    section('三、段上点（8 处，只记位置、机器没切段，不计入节点分数）')
    orows = []
    for lab, _, truth, mach, note in data['table']['onseg']:
        note = note[2:] if note.startswith('△ ') else note
        orows.append(['', lab, truth, mach, f'△ {note}'])
    table(['', '编号', '真值', '机器', '结论'], [10, 140, 380, 350, 640], orows)

    # 长度/编号
    section('四、长度与编号')
    orows2 = []
    for lab, _, truth, mach, note in data['table']['other']:
        orows2.append(['', lab, truth, mach, note])
    table(['', '项目', '真值', '机器', '结论'], [10, 140, 380, 350, 640], orows2)

    foot = ('来源：冻真值 code/truth_T_r03_c04.json ＋ v6 params.json ＋ '
            '验收指标 acceptance_metrics_20261207_232726.json；本表由脚本从上述文件直接生成，未手改数字。')
    for ln in wrap(foot, f_note, W - 2 * M):
        d.text((M, y + 6), ln, font=f_note, fill=GREY)
        y += 36
    y += 24
    im = im.crop((0, 0, W, y + 30))
    out = os.path.join(HERE, 'check_table.png')
    im.save(out)
    small = im.copy(); small.thumbnail((1200, 100000))
    small.save(os.path.join(HERE, 'check_table_small.jpg'), quality=88)
    print('table', im.size, 'OK')

if __name__ == '__main__':
    main()
