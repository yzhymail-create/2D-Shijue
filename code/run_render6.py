# -*- coding: utf-8 -*-
"""第六轮阶段1验收：渲染可靠性（GPT第五轮复审 P0-1/P0-2/P0-3）。

只验渲染产物 + OCR认字率复测，不动下游识别（S2~S7 不跑）。
验收内容：
- P0-1 包围盒预过滤：新旧决策对比（救回/误丢清单）+ 不裁剪整图
  同区域像素对照（差异像素数）+ 边界带新旧对照图。
- P0-2 字体：标题栏/连接器功能名/技术要求三处裁剪，新字体 vs 旧
  DejaVu 对照图；缺字数以 render.json 为准。
- P0-3 RGB 通道：尺寸一致、墨迹 IoU、颜色种数、放大对照图。
- OCR 复测：新全图认字率（编号/长度，口径同 truth_eval）与第五轮
  ocr_5 对比，另报含中文条数变化。
产物：qa/*render6*、qa/fontcheck6*、qa/work_*/ocr_6_*.json；
报告章节追加 docs/试点报告_tileA.md；分析记录追加一行。
纯视觉审计：本脚本读 DXF 仅为渲染对照与裁剪选位（渲染模块同级
QA 工具），不把实体数据喂给识别逻辑。
"""
import glob
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/.pylibs")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import ezdxf  # noqa: E402

import bind as bind1  # noqa: E402
import config  # noqa: E402
import ocr_tile  # noqa: E402
import render3  # noqa: E402

TILES = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0), "work": "work_tileA",
              "prefix": "tileA", "truth": "truth_tileA.json",
              "zoom_drawing": (26480, 700, 26620, 800)},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0), "work": "work_val",
            "prefix": "val", "truth": "truth_val.json",
            "zoom_drawing": (26880, 680, 27020, 780)},
}

FONT_CROPS = [
    ("titleblock", (30350.0, -60.0, 30670.0, 80.0)),
    ("funcname", (26480.0, 560.0, 26740.0, 720.0)),
    ("technotes", (30380.0, 980.0, 30670.0, 1140.0)),
]

CJK_RE = re.compile(r"[一-鿿]")


def load_gray(p):
    return np.array(Image.open(str(p)).convert("L"))


def ocr_rates(truth_path, ocr_items):
    """与 truth_eval 同口径的编号/长度认出率（多重集）。"""
    with open(truth_path, encoding="utf-8") as f:
        truth = json.load(f)
    classified = []
    for it in ocr_items:
        cat, norm = bind1.classify(it["text"])
        classified.append((cat, norm))
    want_len = Counter(str(v) for v in truth["printed_lengths_all"])
    got_len = Counter(n for c, n in classified if c == "INT")
    len_hit = sum(min(want_len[k], got_len.get(k, 0)) for k in want_len)
    want_lab = Counter(n["label"] for n in truth["nodes"]
                       if n["type"] in ("branch", "terminal", "on_segment_pending"))
    got_lab = Counter(n for c, n in classified if c in ("N", "IP", "IPS", "C"))
    lab_hit = sum(min(want_lab[k], got_lab.get(k, 0)) for k in want_lab)
    return {
        "label_hit": lab_hit, "label_total": sum(want_lab.values()),
        "label_rate": round(lab_hit / max(sum(want_lab.values()), 1), 3),
        "length_hit": len_hit, "length_total": sum(want_len.values()),
        "length_rate": round(len_hit / max(sum(want_len.values()), 1), 3),
        "items": len(ocr_items),
        "cjk_items": sum(1 for it in ocr_items if CJK_RE.search(it["text"])),
    }


def boundary_compare(old_png, new_png, out_png, band=240):
    """四边边界带新旧对照图（左/右整高带 + 上/下中央带）。"""
    old = cv2.imread(str(old_png))
    new = cv2.imread(str(new_png))
    h, w = old.shape[:2]
    cx0, cx1 = w // 2 - 600, w // 2 + 600
    parts = []
    for a, b in [(old[:, :band], new[:, :band]),
                 (old[:, w - band:], new[:, w - band:]),
                 (old[:band, cx0:cx1], new[:band, cx0:cx1]),
                 (old[h - band:, cx0:cx1], new[h - band:, cx0:cx1])]:
        parts.append(np.hstack([a, b]))
    # 前两组是竖带（高2400），后两组横带（高240）：分别拼
    vert = np.hstack(parts[:2])
    horiz = np.vstack(parts[2:])
    # 宽度对齐后上下拼
    W = max(vert.shape[1], horiz.shape[1])
    def pad(im):
        if im.shape[1] < W:
            im = np.hstack([im, np.full((im.shape[0], W - im.shape[1], 3), 255, np.uint8)])
        return im
    out = np.vstack([pad(vert), pad(horiz)])
    cv2.imwrite(str(out_png), out)
    return out_png


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    summary = {"ts": ts, "tiles": {}, "font_crops": []}
    ppu = config.PX_PER_UNIT

    for tile, T in TILES.items():
        work = config.QA_DIR / T["work"]
        work.mkdir(parents=True, exist_ok=True)
        print("==== %s render_dual ====" % tile, flush=True)
        full_png, geom_png, meta = render3.render_dual(
            T["bbox"], work, T["prefix"], ppu, "8px")
        rgb_png = Path(meta["output_rgb_png"])
        gf, gg = load_gray(full_png), load_gray(geom_png)
        rgb = np.array(Image.open(str(rgb_png)).convert("RGB"))
        res = {"meta_fonts_missing": meta["fonts"]["total_missing_glyphs"],
               "prefilter": {k: meta["prefilter"][k] for k in
                             ("total", "kept", "dropped", "no_extents_kept")},
               "sizes_equal": gf.shape == gg.shape == rgb.shape[:2],
               "fg_full": int((gf < 128).sum()), "fg_geom": int((gg < 128).sum())}

        # ---- P0-1 决策对比 ----
        doc = ezdxf.readfile(str(config.DXF_PATH))
        kept_new, _, _ = render3._prefilter(doc, T["bbox"], config.RENDER_MARGIN,
                                             config.OFF_LAYERS, mode="extents")
        kept_old, _, _ = render3._prefilter(doc, T["bbox"], config.RENDER_MARGIN,
                                             config.OFF_LAYERS, mode="insert")
        set_new = {e.dxf.handle for e in kept_new}
        set_old = {e.dxf.handle for e in kept_old}
        by_handle = {e.dxf.handle: e for e in doc.modelspace()}
        rescued = [by_handle[h] for h in set_new - set_old]
        lost = [by_handle[h] for h in set_old - set_new]
        res["rescued"] = len(rescued)
        res["rescued_by_type"] = dict(Counter(e.dxftype() for e in rescued))
        res["lost"] = len(lost)
        res["lost_by_type"] = dict(Counter(e.dxftype() for e in lost))
        # 救回样例：插入点在框外、包围盒跨界的文字/块（旧逻辑会丢的）
        x1, y1, x2, y2 = T["bbox"]
        examples = []
        for e in rescued:
            if e.dxftype() in ("TEXT", "MTEXT", "INSERT"):
                ext = render3._entity_extents(e)
                try:
                    ins = e.dxf.insert
                    examples.append({"type": e.dxftype(),
                                     "insert": [round(float(ins.x), 1), round(float(ins.y), 1)],
                                     "extents": [round(v, 1) for v in ext] if ext else None})
                except Exception:
                    pass
            if len(examples) >= 5:
                break
        res["rescued_examples"] = examples
        # 误丢核查：新逻辑丢的必须包围盒确实在框外
        lost_visible = 0
        for e in lost:
            ext = render3._entity_extents(e)
            if ext is None:
                lost_visible += 1  # 算不出却丢了才算问题（新逻辑不会发生）
            elif not (ext[2] < x1 - config.RENDER_MARGIN or ext[0] > x2 + config.RENDER_MARGIN or
                      ext[3] < y1 - config.RENDER_MARGIN or ext[1] > y2 + config.RENDER_MARGIN):
                lost_visible += 1
        res["lost_but_visible"] = lost_visible

        # ---- P0-1 像素对照：不裁剪 vs 包围盒裁剪 ----
        doc2 = ezdxf.readfile(str(config.DXF_PATH))
        nofilter_png = Path("/tmp") / ("%s_nofilter_%s.png" % (T["prefix"], ts))
        render3.render_variant(doc2, T["bbox"], nofilter_png, ppu,
                               mode="none", font_mode="cjk")
        gn = load_gray(nofilter_png)
        diff = int((gn != gf).sum())
        res["pixel_diff_vs_nofilter"] = diff
        res["pixel_diff_max"] = int(np.abs(gn.astype(int) - gf.astype(int)).max())

        # ---- 边界带对照图（旧插入点逻辑 vs 新） ----
        doc3 = ezdxf.readfile(str(config.DXF_PATH))
        old_png = Path("/tmp") / ("%s_oldfilter_%s.png" % (T["prefix"], ts))
        render3.render_variant(doc3, T["bbox"], old_png, ppu,
                               mode="insert", font_mode="cjk")
        bnd_png = config.QA_DIR / ("%s_render6_boundary_%s.png" % (T["prefix"], ts))
        boundary_compare(old_png, full_png, bnd_png)
        res["boundary_compare_png"] = str(bnd_png)
        go = load_gray(old_png)
        res["pixel_diff_old_vs_new"] = int((go != gf).sum())

        # ---- P0-3 RGB 对齐 ----
        ink_full = gf < 128
        ink_rgb = (rgb < 250).any(axis=2)
        inter = int((ink_full & ink_rgb).sum())
        union = int((ink_full | ink_rgb).sum())
        res["rgb_iou"] = round(inter / max(union, 1), 4)
        res["rgb_colors"] = int(len(np.unique(rgb.reshape(-1, 3), axis=0)))
        zx1, zy1, zx2, zy2 = T["zoom_drawing"]
        cx1, cx2 = int((zx1 - x1) * ppu), int((zx2 - x1) * ppu)
        cy1, cy2 = int((y2 - zy2) * ppu), int((y2 - zy1) * ppu)
        side = np.hstack([cv2.cvtColor(gf[cy1:cy2, cx1:cx2], cv2.COLOR_GRAY2BGR),
                          cv2.cvtColor(rgb[cy1:cy2, cx1:cx2], cv2.COLOR_RGB2BGR)])
        rgb_cmp = config.QA_DIR / ("%s_render6_rgb_compare_%s.png" % (T["prefix"], ts))
        cv2.imwrite(str(rgb_cmp), side)
        res["rgb_compare_png"] = str(rgb_cmp)

        # ---- OCR 复测 ----
        print("==== %s OCR ====" % tile, flush=True)
        ocr_items = ocr_tile.recognize_with_angle(gf)
        ocr_path = work / ("ocr_6_%s.json" % ts)
        with open(ocr_path, "w", encoding="utf-8") as f:
            json.dump(ocr_items, f, ensure_ascii=False)
        res["ocr_new"] = ocr_rates(config.CODE_DIR / T["truth"], ocr_items)
        old_files = sorted(glob.glob(str(work / "ocr_5_*.json")))
        if old_files:
            with open(old_files[-1], encoding="utf-8") as f:
                old_items = json.load(f)
            res["ocr_old_file"] = Path(old_files[-1]).name
            res["ocr_old"] = ocr_rates(config.CODE_DIR / T["truth"], old_items)
        summary["tiles"][tile] = res
        print(json.dumps(res, ensure_ascii=False), flush=True)

    # ---- P0-2 字体检查图 ----
    for name, cbbox in FONT_CROPS:
        outs = []
        for mode in ("dejavu", "cjk"):
            doc = ezdxf.readfile(str(config.DXF_PATH))
            p = Path("/tmp") / ("fontcheck_%s_%s_%s.png" % (name, mode, ts))
            render3.render_variant(doc, cbbox, p, ppu, mode="extents",
                                   font_mode=mode)
            outs.append(cv2.imread(str(p)))
        side = np.hstack(outs)
        out_png = config.QA_DIR / ("fontcheck6_%s_%s.png" % (name, ts))
        cv2.imwrite(str(out_png), side)
        summary["font_crops"].append({"name": name, "bbox": list(cbbox),
                                      "png": str(out_png)})
        print("fontcheck", name, out_png, flush=True)

    with open(config.QA_DIR / ("render6_summary_%s.json" % ts), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("SUMMARY_DONE", ts, flush=True)


if __name__ == "__main__":
    main()
