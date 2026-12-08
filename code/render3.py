# -*- coding: utf-8 -*-
"""渲染模块第六轮：三通道输出 + 真实包围盒预过滤 + CJK字体映射。

管线中唯一许碰 DXF 处（需求 R13/R21）：只输出 PNG + render.json，
不把实体坐标/文字内容传给下游，下游只吃像素。

相对第三轮（双图）的改动（GPT 第五轮样本复审 P0-1/P0-2/P0-3）：
- P0-1 预过滤按实体真实包围盒（ezdxf.bbox.extents）与 tile bbox 做
  相交测试，不再只看插入点；算不出包围盒的实体保守保留并计数入
  render.json（prefilter.no_extents_kept）。旧插入点逻辑保留为
  mode="insert" 仅供验收对照，不作正式渲染用。
- P0-2 去掉强制 DejaVu：按 STYLE 名/原字体名关键词映射候选字体族
  （config.STYLE_FONT_RULES），运行时用 matplotlib 字体库探测实际
  字体文件（不写死路径，Windows/Linux 通用），逐样式对实际用到的
  字符做 glyph 覆盖检查，缺字回退 CJK 字体（config.
  FONT_CJK_FALLBACK_FAMILIES）；ezdxf font_manager 回退字体同步设为
  CJK，覆盖 MTEXT 内嵌字体名。映射清单/缺字数写入 render.json。
- P0-3 新增 RGB 辅助通道（ColorPolicy.COLOR_SWAP_BW，保留实体/图层
  彩色与线型，ACI 7 在白底下互换为黑），与全图/无字图同 bbox/
  分辨率/坐标系；只作辅助特征，不写死"某图层=路径"。渲染改源文档
  直渲（draw_entities），图层/线型/样式原生齐全，不再经 tmp 文档
  （tmp 文档缺图层表曾致 RGB 全白）。
- 无字图仍按实体类型跳过 TEXT/MTEXT/ATTRIB（禁止整层关 1filament，
  该层含 LINE/CIRCLE 几何，2026-12-02 实测）。
"""
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

# 路径引导（GPT 完整方案复审 P1-5：清除开发机绝对路径，Windows 可运行）：
# 本地依赖目录由环境变量 HARNESS_LOCAL_LIBS 指定，缺省为项目上级 .pylibs；
# 目录不存在时不硬插（Windows 干净环境按 requirements.txt pip 安装即可）。
_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
_local_libs = Path(os.environ.get(
    "HARNESS_LOCAL_LIBS", str(_PROJECT_ROOT.parent / ".pylibs")))
if _local_libs.is_dir():
    sys.path.insert(0, str(_local_libs))
sys.path.insert(0, str(_CODE_DIR))

import ezdxf  # noqa: E402
from ezdxf import bbox as _ezbbox  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from ezdxf.addons.drawing import RenderContext, Frontend  # noqa: E402
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend  # noqa: E402
from ezdxf.addons.drawing.config import Configuration, ColorPolicy  # noqa: E402
from ezdxf.fonts import fonts as _ezfonts  # noqa: E402

import config  # noqa: E402


def file_sha256(path):
    """计算文件SHA256（来源链R25）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 字体探测

def _probe_font_files():
    """运行时探测可用字体：返回 {family小写: 字体文件路径}。

    用 matplotlib 字体库（扫描系统字体目录，Windows/Linux 通用），
    不写死路径。同 family 多个文件时优先 Regular/400 字重。
    """
    from matplotlib import font_manager as _fm
    best = {}
    for f in _fm.fontManager.ttflist:
        key = f.name.lower()
        score = (0 if str(f.style).lower() == "normal" else 1,
                 abs(int(f.weight) - 400))
        if key not in best or score < best[key][0]:
            best[key] = (score, f.fname)
    return {k: v[1] for k, v in best.items()}


_FT2_CACHE = {}


def _missing_chars(font_path, chars):
    """用 FT2Font 查字体缺哪些字（glyph index==0 视为缺字）。"""
    from matplotlib.ft2font import FT2Font
    if font_path not in _FT2_CACHE:
        _FT2_CACHE[font_path] = FT2Font(font_path)
    ft = _FT2_CACHE[font_path]
    return {ch for ch in chars if ord(ch) >= 32 and ft.get_char_index(ord(ch)) == 0}


def _style_charsets(entities):
    """统计每个文字样式实际用到的字符集（只用于字体覆盖检查）。"""
    charsets = {}
    for e in entities:
        t = e.dxftype()
        try:
            if t == "TEXT":
                style, txt = e.dxf.style, e.dxf.text
            elif t == "MTEXT":
                style, txt = e.dxf.style, e.plain_text()
            elif t == "ATTRIB":
                style, txt = e.dxf.style, e.dxf.text
            else:
                continue
        except Exception:
            continue
        charsets.setdefault(style, set()).update(txt)
    return charsets


def _is_shx_style(font_name, bigfont):
    """SHX 样式判定：字体名 .shx/.shp 结尾或带 bigfont。"""
    fn = (font_name or "").lower()
    return fn.endswith((".shx", ".shp")) or bool(bigfont)


def choose_style_fonts(styles, charsets, probed):
    """为每个样式选字体文件。返回 (mapping, fallback_file, report)。

    styles: [(样式名, 原字体名, bigfont), ...]；mapping: 样式名->字体文件路径。
    选法：规则候选族按序探测，第一个能覆盖该样式全部用字的文件；
    都覆盖不全则取缺字最少的（并列取靠前候选），缺字数记入 report。
    """
    fallback_cands = []
    for fam in config.FONT_CJK_FALLBACK_FAMILIES:
        p = probed.get(fam.lower())
        if p and p not in fallback_cands:
            fallback_cands.append(p)
    fallback_file = fallback_cands[0] if fallback_cands else None

    mapping, report = {}, []
    for name, font_name, bigfont in styles:
        hay = ("%s %s" % (name or "", font_name or "")).lower()
        rule_fams = ()
        for keywords, fams in config.STYLE_FONT_RULES:
            if any(k in hay for k in keywords):
                rule_fams = fams
                break
        cand_files = []
        for fam in list(rule_fams) + list(config.FONT_CJK_FALLBACK_FAMILIES):
            p = probed.get(fam.lower())
            if p and p not in cand_files:
                cand_files.append(p)
        chars = charsets.get(name, set())
        chosen, chosen_missing = None, None
        for p in cand_files:
            missing = _missing_chars(p, chars)
            if not missing:
                chosen, chosen_missing = p, missing
                break
            if chosen is None or len(missing) < len(chosen_missing):
                chosen, chosen_missing = p, missing
        if chosen:
            mapping[name] = chosen
        report.append({
            "style": name,
            "orig_font": font_name,
            "bigfont": bigfont,
            "is_shx": _is_shx_style(font_name, bigfont),
            "chosen_font_file": Path(chosen).name if chosen else None,
            "chars_checked": len(chars),
            "missing_glyphs": len(chosen_missing) if chosen_missing is not None else None,
            "missing_sample": "".join(sorted(chosen_missing)[:20]) if chosen_missing else "",
        })
    return mapping, fallback_file, report


def _apply_font_mapping(doc, mapping, fallback_file):
    """把选好的字体写进文档样式（仅内存，不落盘），并同步 font_manager 回退。

    返回字体报告 dict（写入 render.json）。font_manager 是 ezdxf 全局
    状态，设置回退字体会影响 MTEXT 内嵌字体名解析，属渲染模块内部行为。
    """
    fm = _ezfonts.font_manager
    # 让 font_manager 认识选中的字体文件（不在其扫描目录时补扫所在目录）
    for p in set(mapping.values()) | ({fallback_file} if fallback_file else set()):
        try:
            if not fm.has_font(Path(p).name):
                fm.scan_folder(Path(p).parent)
        except Exception:
            pass
    for st in doc.styles:
        chosen = mapping.get(st.dxf.name)
        if chosen:
            try:
                st.dxf.font = Path(chosen).name
            except Exception:
                pass
    fallback_applied = None
    if fallback_file:
        try:
            fm._fallback_font_name = Path(fallback_file).name
            fallback_applied = fm.fallback_font_name()
        except Exception:
            fallback_applied = None
        # MTEXT 内嵌字体名同义词（解析不到时指向 CJK 回退字体）
        for syn in config.INLINE_FONT_SYNONYMS:
            try:
                fm.add_synonyms({Path(fallback_file).name: syn}, reverse=False)
            except Exception:
                pass
    return {
        "fallback_font_file": Path(fallback_file).name if fallback_file else None,
        "ezdxf_fallback_applied": fallback_applied,
    }


def _prepare_fonts(doc, kept_entities):
    """探测字体 + 逐样式覆盖检查 + 应用映射。返回 (mapping, fallback, style_report)。"""
    probed = _probe_font_files()
    charsets = _style_charsets(kept_entities)
    styles_info = []
    for st in doc.styles:
        try:
            styles_info.append((st.dxf.name, st.dxf.font or "",
                                getattr(st.dxf, "bigfont", "") or ""))
        except Exception:
            pass
    mapping, fallback_file, style_report = choose_style_fonts(
        styles_info, charsets, probed)
    _apply_font_mapping(doc, mapping, fallback_file)
    return mapping, fallback_file, style_report


def _force_dejavu(doc):
    """旧行为（仅验收对照用）：全部样式强制 DejaVu Sans。"""
    try:
        import os as _os
        from matplotlib.font_manager import findfont, FontProperties
        _dejavu = _os.path.basename(findfont(FontProperties(family="DejaVu Sans")))
        for _st in doc.styles:
            try:
                _st.dxf.font = _dejavu
            except Exception:
                pass
    except Exception:
        pass


# ---------------------------------------------------------------- 预过滤

def _entity_extents(e):
    """实体真实包围盒 (minx,miny,maxx,maxy)；算不出返回 None。"""
    try:
        ext = _ezbbox.extents([e])
        if ext.has_data:
            return (float(ext.extmin.x), float(ext.extmin.y),
                    float(ext.extmax.x), float(ext.extmax.y))
    except Exception:
        pass
    return None


def _old_in_bbox(e, x1, y1, x2, y2, margin):
    """第三轮旧逻辑（插入点/顶点判断），仅供验收对照。"""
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


def _prefilter(doc, bbox, margin, off_layers, mode="extents"):
    """预过滤：返回 (kept实体列表, stats, extents表)。

    mode="extents"：按真实包围盒相交（正式）；"insert"：旧插入点逻辑
    （验收对照）；"none"：不裁剪全保留（验收对照）。
    extents表：{id(entity): 包围盒或None}，供验收脚本复用。
    """
    x1, y1, x2, y2 = bbox
    kept, extents_map = [], {}
    stats = Counter()
    by_type_kept, by_type_dropped = Counter(), Counter()
    n_skip_types_total = 0
    for e in doc.modelspace():
        stats["total"] += 1
        try:
            if e.dxf.layer in off_layers:
                stats["off_layer"] += 1
                continue
        except Exception:
            pass
        t = e.dxftype()
        if t in config.SKIP_TEXT_TYPES:
            n_skip_types_total += 1
        if mode == "none":
            keep = True
        elif mode == "insert":
            keep = _old_in_bbox(e, x1, y1, x2, y2, margin)
        else:
            ext = _entity_extents(e)
            extents_map[id(e)] = ext
            if ext is None:
                keep = True  # 算不出包围盒：保守保留
                stats["no_extents_kept"] += 1
            else:
                keep = not (ext[2] < x1 - margin or ext[0] > x2 + margin or
                            ext[3] < y1 - margin or ext[1] > y2 + margin)
        if keep:
            kept.append(e)
            by_type_kept[t] += 1
        else:
            by_type_dropped[t] += 1
    stats["kept"] = len(kept)
    stats["dropped"] = stats["total"] - stats["off_layer"] - len(kept)
    stats["text_entities_total"] = n_skip_types_total
    return kept, {
        "mode": mode,
        "total": stats["total"],
        "off_layer": stats["off_layer"],
        "kept": stats["kept"],
        "dropped": stats["dropped"],
        "no_extents_kept": stats["no_extents_kept"],
        "text_entities_total": n_skip_types_total,
        "by_type_kept": dict(sorted(by_type_kept.items())),
        "by_type_dropped": dict(sorted(by_type_dropped.items())),
    }, extents_map


# ---------------------------------------------------------------- 渲染

def _render_one(doc, kept_entities, out_png, bbox, px_per_unit,
                color_policy=ColorPolicy.BLACK, skip_types=()):
    """渲染单张图（源文档直渲，图层/线型/样式原生齐全）。

    字体映射须在调用前已应用到 doc 样式（见 _prepare_fonts）。
    返回 (w_px, h_px, n_rendered, n_skipped_by_type)。
    """
    x1, y1, x2, y2 = bbox
    w_px = int((x2 - x1) * px_per_unit)
    h_px = int((y2 - y1) * px_per_unit)
    fig = plt.figure(figsize=(w_px / 100.0, h_px / 100.0), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x1, x2)
    ax.set_ylim(y1, y2)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    n_skip = sum(1 for e in kept_entities if e.dxftype() in skip_types)
    ctx = RenderContext(doc)
    cfg = Configuration(color_policy=color_policy)
    backend = MatplotlibBackend(ax)
    Frontend(ctx, backend, config=cfg).draw_entities(
        kept_entities,
        filter_func=lambda e: e.dxftype() not in skip_types)
    ax.set_xlim(x1, x2)
    ax.set_ylim(y1, y2)
    fig.savefig(str(out_png), dpi=100, facecolor="#ffffff")
    plt.close(fig)
    return w_px, h_px, len(kept_entities) - n_skip, n_skip


def render_variant(doc, bbox, out_png, px_per_unit=8.0, mode="extents",
                   skip_types=(), color_policy=ColorPolicy.BLACK,
                   font_mode="cjk"):
    """单张变体渲染（验收对照用）。

    font_mode="cjk"：探测+映射+覆盖检查后渲染；
    font_mode="dejavu"：旧强制 DejaVu 行为（调用方应传新加载的 doc，
    因样式会被改写）。
    """
    kept, stats, _ = _prefilter(doc, bbox, config.RENDER_MARGIN,
                                 config.OFF_LAYERS, mode=mode)
    if font_mode == "dejavu":
        _force_dejavu(doc)
    else:
        _prepare_fonts(doc, kept)
    w, h, n_in, n_skip = _render_one(
        doc, kept, out_png, bbox, px_per_unit,
        color_policy=color_policy, skip_types=skip_types)
    return {"width_px": w, "height_px": h, "rendered": n_in,
            "skipped_by_type": n_skip, "prefilter": stats}


def render_dual(bbox, work_dir, prefix, px_per_unit=8.0, tag="8px"):
    """三通道渲染：全图 + 无字图 + RGB辅助图，同 bbox/分辨率/坐标系。

    写 render_<tag>.json 到 work_dir。返回 (full_png, geom_png, meta)
    （与第三轮签名兼容，RGB 路径在 meta["output_rgb_png"]）。
    """
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.readfile(str(config.DXF_PATH))

    kept, pf_stats, _ = _prefilter(doc, bbox, config.RENDER_MARGIN,
                                    config.OFF_LAYERS, mode="extents")

    # 字体：探测 + 逐样式覆盖检查 + 映射（字符集只算保留实体用到的，
    # 映射覆盖全部样式；应用到源文档内存样式，不落盘）
    mapping, fallback_file, style_report = _prepare_fonts(doc, kept)
    probed_count = len(_probe_font_files())
    total_missing = sum(r["missing_glyphs"] or 0 for r in style_report)

    full_png = work_dir / ("%s_full_%s.png" % (prefix, tag))
    geom_png = work_dir / ("%s_geom_%s.png" % (prefix, tag))
    rgb_png = work_dir / ("%s_rgb_%s.png" % (prefix, tag))
    w, h, n_full, _ = _render_one(doc, kept, full_png, bbox, px_per_unit)
    w2, h2, n_geo, n_skip = _render_one(doc, kept, geom_png, bbox, px_per_unit,
                                        skip_types=config.SKIP_TEXT_TYPES)
    # RGB 辅助通道：保留图层/实体颜色与线型；白底下 ACI 7（白/黑）互换为黑，
    # 彩色原样保留（ColorPolicy.COLOR_SWAP_BW），否则 7 号色在白底不可见
    w3, h3, n_rgb, _ = _render_one(doc, kept, rgb_png, bbox, px_per_unit,
                                   color_policy=ColorPolicy.COLOR_SWAP_BW)
    assert (w, h) == (w2, h2) == (w3, h3), "三图尺寸不一致"

    # font_manager 回退实际生效值（在 _apply_font_mapping 里已设置，取当前值记录）
    try:
        fallback_applied = _ezfonts.font_manager.fallback_font_name()
    except Exception:
        fallback_applied = None

    meta = {
        "source_dxf": str(config.DXF_PATH),
        "source_sha256": file_sha256(config.DXF_PATH),
        "bbox_drawing": list(bbox),
        "px_per_unit": px_per_unit,
        "width_px": w,
        "height_px": h,
        "off_layers": list(config.OFF_LAYERS),
        "font_fix": ("第六轮：按STYLE名/字体名映射候选字体族，运行时探测"
                     "（matplotlib字体库，不写死路径），逐样式glyph覆盖检查，"
                     "缺字回退CJK；ezdxf font_manager回退字体同步设为CJK。"
                     "明细见fonts字段"),
        "renderer": ("harness_2d_reverse/code/render3.py 第六轮"
                     "（ezdxf+matplotlib 源文档直渲；全图/无字图 "
                     "ColorPolicy.BLACK，RGB辅助图 ColorPolicy.COLOR_SWAP_BW"
                     "（彩色保留、ACI7白底互换为黑）；预过滤按真实包围盒）"),
        "output_full_png": str(full_png),
        "output_notext_png": str(geom_png),
        "output_rgb_png": str(rgb_png),
        "entities_kept_full": n_full,
        "entities_kept_notext": n_geo,
        "entities_kept_rgb": n_rgb,
        "text_entities_skipped_in_notext": pf_stats["text_entities_total"],
        "skip_text_types": list(config.SKIP_TEXT_TYPES),
        "prefilter": pf_stats,
        "fonts": {
            "probed_family_count": probed_count,
            "fallback_font_file": Path(fallback_file).name if fallback_file else None,
            "ezdxf_fallback_applied": fallback_applied,
            "total_missing_glyphs": total_missing,
            "style_mapping": style_report,
        },
        "note": ("无字图仅跳过文字实体类型，不关图层（1filament层含几何，"
                 "整层关会丢几何）；RGB图只作辅助特征，不写死图层语义；"
                 "预过滤算不出包围盒的实体保守保留并计数"),
    }
    with open(work_dir / ("render_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("render3 full:", full_png, w, "x", h, "kept", n_full, flush=True)
    print("render3 geom:", geom_png, "kept", n_geo, flush=True)
    print("render3 rgb:", rgb_png, "kept", n_rgb, flush=True)
    print("render3 fonts: fallback=%s missing=%d prefilter kept=%d dropped=%d "
          "no_extents_kept=%d" % (meta["fonts"]["fallback_font_file"],
                                  total_missing, pf_stats["kept"],
                                  pf_stats["dropped"],
                                  pf_stats["no_extents_kept"]), flush=True)
    return full_png, geom_png, meta


if __name__ == "__main__":
    render_dual(config.TILEA_BBOX, config.WORK_DIR, "tileA", config.PX_PER_UNIT, "8px")
