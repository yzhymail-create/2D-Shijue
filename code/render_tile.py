# -*- coding: utf-8 -*-
"""渲染模块：管线中唯一许碰DXF处（需求R13/R21）。

只输出PNG像素图 + render.json（源文件哈希/分辨率/bbox/图层/字体）。
下游模块不许读DXF实体；本模块不把实体坐标/文字内容传给下游。
复用 visual_tracer/render.py 的 render_dxf（含SHX字体修复打在tmp文档上）。
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/visual_tracer")
sys.path.insert(0, "/home/hatch/workspace/.pylibs")

from render import render_dxf  # noqa: E402  visual_tracer 渲染器（唯一DXF接触点）

import config  # noqa: E402


def file_sha256(path):
    """计算文件SHA256（来源链R25）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def render_tile(px_per_unit, tag):
    """渲染tileA为PNG并写render.json。返回 (png_path, render_meta)。"""
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    png_path = config.WORK_DIR / ("tileA_%s.png" % tag)
    w_px, h_px = render_dxf(
        str(config.DXF_PATH), str(png_path), bbox=config.TILEA_BBOX,
        px_per_unit=px_per_unit, off_layers=config.OFF_LAYERS,
        margin=config.RENDER_MARGIN)
    meta = {
        "source_dxf": str(config.DXF_PATH),
        "source_sha256": file_sha256(config.DXF_PATH),
        "bbox_drawing": list(config.TILEA_BBOX),
        "px_per_unit": px_per_unit,
        "width_px": w_px,
        "height_px": h_px,
        "off_layers": list(config.OFF_LAYERS),
        "font_fix": "DejaVuSans.ttf forced on draw_doc styles (visual_tracer render.py)",
        "renderer": "visual_tracer/render.py render_dxf (ezdxf+matplotlib, ColorPolicy.BLACK)",
        "output_png": str(png_path),
    }
    with open(config.WORK_DIR / ("render_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return png_path, meta


if __name__ == "__main__":
    p, m = render_tile(config.PX_PER_UNIT, "8px")
    print("rendered", p, m["width_px"], "x", m["height_px"])
