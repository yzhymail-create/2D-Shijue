# -*- coding: utf-8 -*-
"""CG008 补证据包生成（2026-12-14）。

纯视觉：裁切来自图块渲染 PNG 像素拼接；标注折线来自程序提取的
global_arcs（像素追踪产物），不读 DXF 实体。
焦点 (26952.75, 474.0) 恰在四图块交界角点。
"""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa" / "cg008_evidence_20261214"
OUT.mkdir(parents=True, exist_ok=True)
PX = 8.0
# 拼接画布范围（图纸单位）
CX0, CY0, CX1, CY1 = 26570.0, 174.0, 27310.0, 714.0
TILES = {
    "T_r02_c03": (26570.0, 414.0, 26970.0, 714.0),
    "T_r02_c04": (26910.0, 414.0, 27310.0, 714.0),
    "T_r03_c03": (26570.0, 174.0, 26970.0, 474.0),
    "T_r03_c04": (26910.0, 174.0, 27310.0, 474.0),
}


def to_px(x, y, ox, oy_top):
    return ((x - ox) * PX, (oy_top - y) * PX)


def build_canvas():
    w, h = int((CX1 - CX0) * PX), int((CY1 - CY0) * PX)
    canvas = Image.new("RGB", (w, h), "white")
    for tile, (x0, y0, x1, y1) in TILES.items():
        im = Image.open(ROOT / "qa" / "tiles" / tile / f"{tile}_full_8px.png")
        canvas.paste(im, (int((x0 - CX0) * PX), int((CY1 - y1) * PX)))
    return canvas


def crop(canvas, box):
    x0, y0, x1, y1 = box
    return canvas.crop((int((x0 - CX0) * PX), int((CY1 - y1) * PX),
                        int((x1 - CX0) * PX), int((CY1 - y0) * PX)))


def main():
    canvas = build_canvas()
    arcs = {}
    d = json.loads((ROOT / "qa/stitch_pilot/stitch_result_65tiles.json")
                   .read_text(encoding="utf-8"))
    for a in d["global_arcs"]:
        if a["global_arc_id"] in ("GA621", "GA622", "GA623"):
            arcs[a["global_arc_id"]] = a["points_drawing"]

    # 大裁切：覆盖焦点、两候选全程及对侧走向（GA623 远端 26993,524 外扩）
    box = (26820.0, 340.0, 27180.0, 680.0)
    big = crop(canvas, box)
    big.save(OUT / "CG008_bigcrop_unmarked.png")

    ann = big.copy()
    dr = ImageDraw.Draw(ann)
    colors = {"GA621": (0, 160, 0), "GA622": (230, 0, 0), "GA623": (0, 0, 230)}
    for gid, pts in arcs.items():
        pp = [to_px(x, y, box[0], box[3]) for x, y in pts]
        dr.line(pp, fill=colors[gid], width=5)
    fx, fy = to_px(26952.75, 474.0, box[0], box[3])
    dr.ellipse([fx - 18, fy - 18, fx + 18, fy + 18], outline=(255, 140, 0), width=5)
    # 图块边界：x=26970（c03 右缘）、y=474（r02/r03 交界）
    bx, _ = to_px(26970.0, 474.0, box[0], box[3])
    dr.line([(bx, 0), (bx, ann.height)], fill=(255, 140, 0), width=3)
    dr.line([(0, fy), (ann.width, fy)], fill=(255, 140, 0), width=3)
    dr.text((fx + 24, fy - 30), "focus GA621 end-a", fill=(255, 140, 0))
    dr.text((bx + 8, 10), "tile edge x=26970", fill=(255, 140, 0))
    for gid, (lx, ly) in {"GA621": (26944, 462), "GA622": (26966, 492),
                          "GA623": (26990, 520)}.items():
        px, py = to_px(lx, ly, box[0], box[3])
        dr.text((px + 10, py), gid, fill=colors[gid])
    ann.save(OUT / "CG008_bigcrop_annotated.png")

    # 更宽上下文：看走向终点周边节点/连接器/文字
    wide = crop(canvas, (26700.0, 300.0, 27310.0, 714.0))
    wide.save(OUT / "CG008_wide_unmarked.png")

    for f in sorted(OUT.glob("*.png")):
        b = f.read_bytes()
        print(f.name, len(b), hashlib.sha256(b).hexdigest())


if __name__ == "__main__":
    main()
