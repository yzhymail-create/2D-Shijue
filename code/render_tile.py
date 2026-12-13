# -*- coding: utf-8 -*-
"""渲染模块：管线中唯一许碰DXF处（需求R13/R21）。

只输出PNG像素图 + render.json（源文件哈希/分辨率/bbox/图层/字体）。
下游模块不许读DXF实体；本模块不把实体坐标/文字内容传给下游。
复用 visual_tracer/render.py 的 render_dxf（含SHX字体修复打在tmp文档上）。
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import config  # noqa: E402

# 2026-12-13 R19-10：render_dxf 改为懒加载（首次渲染时才 import）。
# 原因与 ocr_tile.py 相同：以前顶层 import render，任何 import
# render_tile 的模块（run_pilot2 等）在没有 visual_tracer 的干净
# 环境（CI 新检出、Windows 交付）里连 import 都失败，哪怕调用方
# 根本不渲染。懒加载后：不渲染的调用方不再被拖累；真正渲染时若
# 渲染器缺失，仍明确报错，不静默降级。
# 另：原来写死的开发机绝对路径（/home/hatch/workspace/visual_tracer、
# /home/hatch/workspace/.pylibs）一并清除，改走与 ocr_tile.py 相同
# 的口径：HARNESS_VISUAL_TRACER 环境变量，缺省为项目上级 visual_tracer。
_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_vt_dir = Path(os.environ.get(
    "HARNESS_VISUAL_TRACER", str(_PROJECT_ROOT.parent / "visual_tracer")))


_render_dxf = None


def _get_render_dxf():
    """首次渲染时才 import visual_tracer/render.py 的 render_dxf。"""
    global _render_dxf
    if _render_dxf is not None:
        return _render_dxf
    if (_vt_dir / "render.py").is_file() and str(_vt_dir) not in sys.path:
        sys.path.insert(0, str(_vt_dir))
    try:
        from render import render_dxf  # noqa: E402  visual_tracer 渲染器（唯一DXF接触点）
    except ImportError as _e:
        raise ImportError(
            "找不到 visual_tracer/render.py：请把 visual_tracer 目录放在"
            "项目上级目录，或设置环境变量 HARNESS_VISUAL_TRACER 指向它"
            "（当前尝试路径：%s）。" % _vt_dir) from _e
    _render_dxf = render_dxf
    return _render_dxf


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
    w_px, h_px = _get_render_dxf()(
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
