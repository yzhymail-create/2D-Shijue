# -*- coding: utf-8 -*-
"""渲染模块第三轮：双图输出（管线中唯一许碰DXF处，需求R13/R21）。

相对 render_tile.py（经 visual_tracer/render.py）的改动：
- 同一 bbox/分辨率出两张图：全图（供OCR认字）与无字图（供trace追踪）。
- 无字图在渲染预过滤阶段跳过 TEXT/MTEXT/ATTRIB 实体，只画几何。
  背景（2026-12-02 实测）：文字全在 1filament 层，但该层还有
  LINE/CIRCLE 等几何，整层隐藏会丢几何，禁止整层关；按实体类型跳过
  才是正解。tileA/验证区 bbox 内 INSERT 数为 0（实测），块内文字
  不会经 INSERT 漏进无字图；若后续图块有 INSERT，须另行处理并在
  render.json 注明。
- 只输出 PNG + render.json（源哈希/分辨率/bbox/图层/字体/跳过计数），
  不把实体坐标/文字内容传给下游；下游只吃像素。
渲染逻辑与 visual_tracer/render.py 一致（SHX 字体修复打在 prefilter
的 tmp 文档上、ColorPolicy.BLACK、finalize=False），仅多一个按类型跳过。
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ezdxf  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from ezdxf.addons.drawing import RenderContext, Frontend  # noqa: E402
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend  # noqa: E402
from ezdxf.addons.drawing.config import Configuration, ColorPolicy  # noqa: E402

import config  # noqa: E402


def file_sha256(path):
    """计算文件SHA256（来源链R25）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _entity_in_bbox(e, x1, y1, x2, y2, margin):
    """快速图元-bbox相交测试（仅渲染加速，同 visual_tracer/render.py）。"""
    try:
        t = e.dxftype()
        pts = []
        if t == "LINE":
            pts = [e.dxf.start, e.dxf.end]
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
        elif t in ("CIRCLE", "ARC"):
            c, r = e.dxf.center, e.dxf.radius
            return not (c[0] + r < x1 - margin or c[0] - r > x2 + margin or
                        c[1] + r < y1 - margin or c[1] - r > y2 + margin)
        elif t in ("TEXT", "MTEXT", "INSERT", "POINT"):
            pts = [e.dxf.insert]
        elif t == "POLYLINE":
            pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
        else:
            return True
        for p in pts:
            if x1 - margin <= p[0] <= x2 + margin and y1 - margin <= p[1] <= y2 + margin:
                return True
        if pts:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return not (max(xs) < x1 - margin or min(xs) > x2 + margin or
                        max(ys) < y1 - margin or min(ys) > y2 + margin)
        return False
    except Exception:
        return True


def _render_one(doc, out_png, bbox, px_per_unit, off_layers, margin, skip_types=()):
    """渲染单张图。skip_types 非空时在预过滤阶段跳过这些实体类型。

    返回 (w_px, h_px, n_kept, n_skipped_by_type)。
    """
    msp = doc.modelspace()
    x1, y1, x2, y2 = bbox
    w_units, h_units = x2 - x1, y2 - y1
    w_px = int(w_units * px_per_unit)
    h_px = int(h_units * px_per_unit)
    fig = plt.figure(figsize=(w_px / 100.0, h_px / 100.0), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x1, x2)
    ax.set_ylim(y1, y2)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    tmp = ezdxf.new()
    tmp_msp = tmp.modelspace()
    n_in, n_skip = 0, 0
    for e in msp:
        try:
            if e.dxf.layer in off_layers:
                continue
        except Exception:
            pass
        if e.dxftype() in skip_types:
            n_skip += 1
            continue
        if _entity_in_bbox(e, x1, y1, x2, y2, margin):
            try:
                tmp_msp.add_foreign_entity(e)
                n_in += 1
            except Exception:
                pass
    # SHX字体修复必须打在tmp（实际渲染文档）上，同 visual_tracer 教训
    try:
        import os as _os
        from matplotlib.font_manager import findfont, FontProperties
        _dejavu = _os.path.basename(findfont(FontProperties(family="DejaVu Sans")))
        for _st in tmp.styles:
            try:
                _st.dxf.font = _dejavu
            except Exception:
                pass
    except Exception:
        pass
    ctx = RenderContext(tmp)
    cfg = Configuration(color_policy=ColorPolicy.BLACK)
    backend = MatplotlibBackend(ax)
    Frontend(ctx, backend, config=cfg).draw_layout(tmp_msp, finalize=False)
    ax.set_xlim(x1, x2)
    ax.set_ylim(y1, y2)
    fig.savefig(str(out_png), dpi=100, facecolor="#ffffff")
    plt.close(fig)
    return w_px, h_px, n_in, n_skip


def render_dual(bbox, work_dir, prefix, px_per_unit=8.0, tag="8px"):
    """双图渲染：全图 <prefix>_full_<tag>.png + 无字图 <prefix>_geom_<tag>.png。

    两图同 bbox/同分辨率/同坐标系。写 render_<tag>.json 到 work_dir。
    返回 (full_png, notext_png, meta)。
    """
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.readfile(str(config.DXF_PATH))
    full_png = work_dir / ("%s_full_%s.png" % (prefix, tag))
    notext_png = work_dir / ("%s_geom_%s.png" % (prefix, tag))
    w, h, n_full, _ = _render_one(doc, full_png, bbox, px_per_unit,
                                  config.OFF_LAYERS, config.RENDER_MARGIN)
    w2, h2, n_geo, n_skip = _render_one(doc, notext_png, bbox, px_per_unit,
                                        config.OFF_LAYERS, config.RENDER_MARGIN,
                                        skip_types=config.SKIP_TEXT_TYPES)
    assert (w, h) == (w2, h2), "双图尺寸不一致"
    meta = {
        "source_dxf": str(config.DXF_PATH),
        "source_sha256": file_sha256(config.DXF_PATH),
        "bbox_drawing": list(bbox),
        "px_per_unit": px_per_unit,
        "width_px": w,
        "height_px": h,
        "off_layers": list(config.OFF_LAYERS),
        "font_fix": "DejaVuSans.ttf forced on draw_doc(tmp) styles",
        "renderer": "harness_2d_reverse/code/render3.py (ezdxf+matplotlib, ColorPolicy.BLACK)",
        "output_full_png": str(full_png),
        "output_notext_png": str(notext_png),
        "entities_kept_full": n_full,
        "entities_kept_notext": n_geo,
        "text_entities_skipped_in_notext": n_skip,
        "skip_text_types": list(config.SKIP_TEXT_TYPES),
        "note": "无字图仅跳过文字实体类型，不关图层（1filament层含几何，整层关会丢几何）；bbox内INSERT实测为0，块内文字不漏入",
    }
    with open(work_dir / ("render_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("render3 full:", full_png, w, "x", h, "kept", n_full, flush=True)
    print("render3 notext:", notext_png, "kept", n_geo, "skipped_text", n_skip, flush=True)
    return full_png, notext_png, meta


if __name__ == "__main__":
    render_dual(config.BBOX, config.WORK_DIR, "tileA", config.PX_PER_UNIT, "8px")
