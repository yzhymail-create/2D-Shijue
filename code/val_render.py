# -*- coding: utf-8 -*-
"""独立验证区渲染：只碰DXF出PNG+render.json（运行时切换BBOX，不改config.py文件、不改任何阈值）。"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/visual_tracer")
sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from render import render_dxf  # noqa: E402
import config  # noqa: E402

VAL_BBOX = (26800.0, 550.0, 27200.0, 850.0)
VAL_WORK = config.ROOT / "qa" / "work_val"


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def render_val(bbox=VAL_BBOX, px_per_unit=8.0, tag="8px"):
    VAL_WORK.mkdir(parents=True, exist_ok=True)
    png_path = VAL_WORK / ("val_%s.png" % tag)
    w_px, h_px = render_dxf(
        str(config.DXF_PATH), str(png_path), bbox=bbox,
        px_per_unit=px_per_unit, off_layers=config.OFF_LAYERS,
        margin=config.RENDER_MARGIN)
    meta = {
        "source_dxf": str(config.DXF_PATH),
        "source_sha256": file_sha256(config.DXF_PATH),
        "bbox_drawing": list(bbox),
        "px_per_unit": px_per_unit,
        "width_px": w_px,
        "height_px": h_px,
        "off_layers": list(config.OFF_LAYERS),
        "font_fix": "DejaVuSans.ttf forced on draw_doc styles (visual_tracer render.py)",
        "renderer": "visual_tracer/render.py render_dxf (ezdxf+matplotlib, ColorPolicy.BLACK)",
        "output_png": str(png_path),
        "note": "独立验证区渲染；config.py文件未改，BBOX仅在本脚本运行时传入",
    }
    with open(VAL_WORK / ("render_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return png_path, meta


if __name__ == "__main__":
    p, m = render_val()
    print("rendered", p, m["width_px"], "x", m["height_px"], m["bbox_drawing"])
