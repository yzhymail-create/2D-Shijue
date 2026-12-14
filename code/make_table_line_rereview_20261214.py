# -*- coding: utf-8 -*-
"""18 条表横线 GPT 复审材料生成（2026-12-14）。

背景：GPT 第十九轮否决之前的确认（同模型复核非独立验证、三块
overlay 与原图逐像素相同、证据裁切带红线非盲审、候选完整性未证）。
本脚本备齐三份复审材料，产物在 qa/table_line_rereview_20261214/：

1. 无标记原图 + 与证据裁切同框（crop_px）的无标记裁切（盲审用）。
2. 真 overlay：用程序数据（results.json 候选 bbox + params.json
   tables_masked）在原图上绘制，逐像素比对证明与原图有差异。
3. 候选完整性检查：与候选生成不同的方法——逐行墨迹游程检测
   （候选生成用的是连通域+PCA+骨架端点），枚举三块图全部长横线，
   与 18 候选、表掩膜逐条对账。

纪律：纯视觉，只读像素与程序已产出的数据文件，不读 DXF 图元；
不写回人工真值。运行：
  PYTHONPATH=/home/hatch/workspace/.pylibs \
  ~/workspace/.py312/python/bin/python3.12 code/make_table_line_rereview_20261214.py
"""
import hashlib
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa" / "table_line_rereview_20261214"
TILES = ["T_r04_c06", "T_r04_c09", "T_r04_c10"]
INK_T = 200          # 墨迹阈值（灰度 < 200），与审计代码同一墨迹定义
MIN_RUN = 100        # 长横线最小游程（px）；候选长 502/443，留足余量
MIN_RUN_SHORT = 50   # 敏感性复查的短游程阈值


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def font(size):
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(cand).exists():
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default()


def load_candidates():
    """18 候选：results.json table_rule_crops + 证据 manifest 的 L 编号。"""
    res = json.loads((ROOT / "qa/muse_tile_audit_20261213/results.json")
                     .read_text(encoding="utf-8"))
    man = json.loads((ROOT / "qa/muse_tile_audit_20261213/table_rule_evidence"
                      / "manifest_20261213_164952.json").read_text(encoding="utf-8"))
    by_key = {(c["tile"], c["center_px"][1]): c for c in res["table_rule_crops"]}
    out = []
    for m in man:
        c = by_key[(m["tile"], m["center_px"][1])]
        out.append({"line": m["line"], "tile": m["tile"],
                    "center_px": m["center_px"], "bbox_px": c["bbox_px"],
                    "crop_px": m["crop_px"]})
    assert len(out) == 18
    return out


def row_runs(ink_row, min_run):
    """单行墨迹游程 [(x0, x1)]（闭区间），长度 >= min_run。"""
    runs = []
    d = np.diff(np.concatenate(([0], ink_row.view(np.int8), [0])))
    starts = np.nonzero(d == 1)[0]
    ends = np.nonzero(d == -1)[0] - 1
    for s, e in zip(starts, ends):
        if e - s + 1 >= min_run:
            runs.append((int(s), int(e)))
    return runs


def detect_hlines(gray, min_run=MIN_RUN):
    """逐行游程聚类成长横线段。

    相邻行（y 间隔 <=2）且 x 区间重叠的游程并为一段。
    返回 [{y0,y1,x0,x1,max_run,rows}]，按 y 排序。
    """
    ink = gray < INK_T
    segs = []          # 进行中的段
    done = []
    for y in range(ink.shape[0]):
        runs = row_runs(ink[y], min_run)
        used = set()
        for (x0, x1) in runs:
            best = None
            for i, s in enumerate(segs):
                if i in used or y - s["y1"] > 2:
                    continue
                if x0 <= s["x1"] and s["x0"] <= x1:  # x 重叠
                    best = i
                    break
            if best is None:
                segs.append({"y0": y, "y1": y, "x0": x0, "x1": x1,
                             "max_run": x1 - x0 + 1, "rows": 1})
                used.add(len(segs) - 1)
            else:
                s = segs[best]
                s["y1"] = y
                s["x0"] = min(s["x0"], x0)
                s["x1"] = max(s["x1"], x1)
                s["max_run"] = max(s["max_run"], x1 - x0 + 1)
                s["rows"] += 1
                used.add(best)
        # 长时间无新游程的段收尾
        still = []
        for s in segs:
            if y - s["y1"] > 2:
                done.append(s)
            else:
                still.append(s)
        segs = still
    done.extend(segs)
    done.sort(key=lambda s: (s["y0"], s["x0"]))
    return done


def classify_segment(seg, tile_cands, masks):
    """段分类：candidate（对上候选）/ in_mask（表掩膜内）/
    spans_mask_gap（横贯掩膜与缺口）/ unmatched（掩膜外未对上）。"""
    yc = (seg["y0"] + seg["y1"]) / 2.0
    for c in tile_cands:
        bx, by, bw, bh = c["bbox_px"]
        if abs(yc - c["center_px"][1]) <= 3 and seg["x0"] <= bx + bw and bx <= seg["x1"]:
            return "candidate:" + c["line"]
    # 与掩膜的关系：段的 x 区间落在掩膜 x 区间内的比例
    seg_len = seg["x1"] - seg["x0"] + 1
    in_mask_len = 0
    y_in_mask = False
    for (tx, ty, tw, th) in masks:
        if ty - 2 <= yc <= ty + th + 2:
            y_in_mask = True
            lo, hi = max(seg["x0"], tx), min(seg["x1"], tx + tw - 1)
            if hi >= lo:
                in_mask_len += hi - lo + 1
    frac = in_mask_len / seg_len if seg_len else 0.0
    if y_in_mask and frac >= 0.98:
        return "in_mask"
    if y_in_mask and frac > 0.0:
        return "spans_mask_gap"
    return "unmatched"


def main():
    (OUT / "orig").mkdir(parents=True, exist_ok=True)
    (OUT / "crops_unmarked").mkdir(exist_ok=True)
    (OUT / "overlay").mkdir(exist_ok=True)
    (OUT / "completeness").mkdir(exist_ok=True)
    cands = load_candidates()
    report = {"tiles": {}, "candidates": cands}

    for tile in TILES:
        src_tiles = ROOT / "qa" / "tiles" / tile / f"{tile}_full_8px.png"
        src_pkg = ROOT / "qa" / "tile_audit_20261213" / tile / f"{tile}_orig.png"
        dst = OUT / "orig" / f"{tile}_orig.png"
        shutil.copyfile(src_tiles, dst)
        params = json.loads((ROOT / "qa" / "tiles" / tile / "params.json")
                            .read_text(encoding="utf-8"))
        masks = params.get("tables_masked") or []
        tile_cands = [c for c in cands if c["tile"] == tile]
        orig = Image.open(dst).convert("RGB")
        gray = cv2.imread(str(dst), cv2.IMREAD_GRAYSCALE)
        tinfo = {
            "orig_source": str(src_tiles.relative_to(ROOT)),
            "orig_sha256": sha256_file(dst),
            "audit_pkg_orig_sha256": sha256_file(src_pkg),
            "orig_matches_audit_pkg": sha256_file(dst) == sha256_file(src_pkg),
            "image_size_px": list(orig.size),
            "tables_masked": masks,
            "candidates": [c["line"] for c in tile_cands],
        }

        # ---- 1. 无标记裁切（与证据版同 crop_px）----
        for c in tile_cands:
            x0, y0, x1, y1 = c["crop_px"]
            crop = orig.crop((x0, y0, x1, y1))
            crop.save(OUT / "crops_unmarked"
                      / f"{c['line']}_{tile}_crop_unmarked.png")

        # ---- 2. 真 overlay：掩膜（蓝）+ 候选段（红）+ 编号 ----
        img = orig.convert("RGBA")
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        dl = ImageDraw.Draw(layer)
        for (tx, ty, tw, th) in masks:
            dl.rectangle([tx, ty, tx + tw - 1, ty + th - 1],
                         fill=(0, 80, 255, 45), outline=(0, 80, 255, 255), width=4)
        img = Image.alpha_composite(img, layer).convert("RGB")
        d = ImageDraw.Draw(img)
        fnt = font(44)
        for c in tile_cands:
            bx, by, bw, bh = c["bbox_px"]
            cy = c["center_px"][1]
            d.line([(bx, cy), (bx + bw - 1, cy)], fill=(255, 0, 0), width=7)
            d.ellipse([c["center_px"][0] - 26, cy - 26,
                       c["center_px"][0] + 26, cy + 26],
                      outline=(255, 0, 0), width=6)
            d.text((bx, cy - 58), c["line"], fill=(255, 0, 0), font=fnt)
        ov_path = OUT / "overlay" / f"{tile}_overlay_rereview.png"
        img.save(ov_path)
        diff = int(np.any(np.array(img) != np.array(orig), axis=2).sum())
        tinfo["overlay_file"] = str(ov_path.relative_to(ROOT))
        tinfo["overlay_diff_px_vs_orig"] = diff

        # ---- 3. 完整性：逐行游程枚举长横线并对账 ----
        segs = detect_hlines(gray, MIN_RUN)
        for s in segs:
            s["class"] = classify_segment(s, tile_cands, masks)
        segs_short = detect_hlines(gray, MIN_RUN_SHORT)
        extra_short = []
        for s in segs_short:
            if s["max_run"] < MIN_RUN:
                s["class"] = classify_segment(s, tile_cands, masks)
                extra_short.append(s)
        tinfo["hlines_min_run_100"] = segs
        tinfo["hlines_extra_min_run_50"] = extra_short
        # 完整性标注图：候选=红、掩膜内=灰、横贯=橙、未对上=品红
        cimg = orig.copy()
        cd = ImageDraw.Draw(cimg)
        colors = {"in_mask": (150, 150, 150), "spans_mask_gap": (255, 140, 0),
                  "unmatched": (255, 0, 255)}
        for s in segs:
            cls = s["class"]
            col = (255, 0, 0) if cls.startswith("candidate") else colors[cls]
            yc = (s["y0"] + s["y1"]) // 2
            cd.line([(s["x0"], yc), (s["x1"], yc)], fill=col, width=5)
            cd.text((s["x0"] + 6, yc - 50), f"y={yc} {cls}",
                    fill=col, font=font(36))
        cpath = OUT / "completeness" / f"{tile}_hlines_annotated.png"
        cimg.save(cpath)
        tinfo["completeness_annotated"] = str(cpath.relative_to(ROOT))
        cdiff = int(np.any(np.array(cimg) != np.array(orig), axis=2).sum())
        tinfo["completeness_diff_px_vs_orig"] = cdiff
        report["tiles"][tile] = tinfo
        print(tile, "overlay_diff", diff, "hlines>=100", len(segs),
              {k: sum(1 for s in segs if s["class"] == k or
                      s["class"].startswith(k + ":"))
               for k in ["candidate", "in_mask", "spans_mask_gap", "unmatched"]},
              "extra50", len(extra_short))

    (OUT / "completeness" / "completeness_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("written", OUT / "completeness" / "completeness_report.json")


if __name__ == "__main__":
    main()
