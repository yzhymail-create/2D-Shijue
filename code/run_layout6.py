# -*- coding: utf-8 -*-
"""第六轮阶段2运行入口：版面分区（GPT第五轮复审P0-4）。

流程：
  1. 整图概览渲染（1px/单位，全图+无字图；已存在则复用并核对参数）
  2. layout.analyze_overview → 整图分区
  3. 两块 tile（8px/单位既有渲染图）内孔位小表 + 风险区
  4. 写 layout.json（qa/work_overview/layout.json 稳定路径供 zone 消费，
     另存带时间戳副本到 qa/）
  5. 叠加图：整图分区图 + 两块放大图（孔位表/风险/真值节点）
  6. 真值落点核对：真值节点/段逐个查落在哪个区（只读真值，不改）

三层状态（R44）：本脚本只产程序层结果；分区与风险区的人工确认
未做（状态=候选/未确认），项目层不判达标。
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from PIL import Image, ImageDraw

import config
import layout as L
import render3

OV_DIR = config.QA_DIR / "work_overview"
TS = time.strftime("%Y%m%d_%H%M%S")
TILES = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0),
              "work": config.QA_DIR / "work_tileA", "prefix": "tileA",
              "truth": "truth_tileA.json"},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0),
            "work": config.QA_DIR / "work_val", "prefix": "val",
            "truth": "truth_val.json"},
}


def ensure_overview():
    """概览渲染：缺失才渲（全图+无字图，1px/单位），存在则核对元数据。"""
    OV_DIR.mkdir(parents=True, exist_ok=True)
    full = OV_DIR / "overview_full_1px.png"
    geom = OV_DIR / "overview_geom_1px.png"
    meta_p = OV_DIR / "render_overview_1px.json"
    if full.exists() and geom.exists() and meta_p.exists():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        assert meta["bbox_drawing"] == list(config.OVERVIEW_BBOX), meta
        assert meta["px_per_unit"] == config.OVERVIEW_PX_PER_UNIT
        print("overview reuse:", full.name, geom.name, flush=True)
        return full, geom, meta
    import ezdxf
    doc = ezdxf.readfile(str(config.DXF_PATH))
    meta = {"bbox_drawing": list(config.OVERVIEW_BBOX),
            "px_per_unit": config.OVERVIEW_PX_PER_UNIT,
            "source_dxf": str(config.DXF_PATH),
            "source_sha256": render3.file_sha256(config.DXF_PATH)}
    for name, kw in (("overview_full_1px.png", {}),
                     ("overview_geom_1px.png",
                      {"skip_types": config.SKIP_TEXT_TYPES})):
        meta[name] = render3.render_variant(
            doc, config.OVERVIEW_BBOX, OV_DIR / name,
            px_per_unit=config.OVERVIEW_PX_PER_UNIT, **kw)
        print("rendered", name, flush=True)
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    return full, geom, meta


def category_at(zones, x, y):
    """图纸坐标点落在哪个区（小表>大表/标题>说明>排板，取最具体者）。"""
    order = {L.CAT_CAVITY: 0, L.CAT_BIG_TABLE: 1, L.CAT_TITLE: 1,
             L.CAT_NOTES: 2, L.CAT_FORMBOARD: 3}
    hits = []
    for z in zones:
        zx1, zy1, zx2, zy2 = z["bbox_drawing"]
        if zx1 <= x <= zx2 and zy1 <= y <= zy2:
            hits.append((order[z["category"]], z["area_units2"], z))
    if not hits:
        return None
    hits.sort(key=lambda t: (t[0], t[1]))
    return hits[0][2]


def truth_check(zones, tile):
    """真值落点核对（只读）：节点逐个、段沿直线采样9点查区类别。"""
    truth = json.loads((config.CODE_DIR / TILES[tile]["truth"])
                       .read_text(encoding="utf-8"))
    nodes = {n["label"]: n for n in truth["nodes"]}
    node_rows, bad_nodes = [], []
    for n in truth["nodes"]:
        z = category_at(zones, n["x"], n["y"])
        cat = z["category"] if z else "none"
        node_rows.append({"label": n["label"], "type": n["type"],
                          "x": n["x"], "y": n["y"], "category": cat,
                          "zone_id": z["zone_id"] if z else None})
        if cat != L.CAT_FORMBOARD:
            bad_nodes.append(node_rows[-1])
    edge_rows, bad_edges = [], []
    for e in truth["edges"]:
        a, b = nodes.get(e["a"]), nodes.get(e["b"])
        if not a or not b:
            edge_rows.append({"edge": "%s-%s" % (e["a"], e["b"]),
                              "error": "端点不在真值节点表"})
            continue
        cats = []
        for i in range(9):
            t = i / 8.0
            x = a["x"] + (b["x"] - a["x"]) * t
            y = a["y"] + (b["y"] - a["y"]) * t
            z = category_at(zones, x, y)
            cats.append(z["category"] if z else "none")
        non_form = [c for c in cats if c != L.CAT_FORMBOARD]
        row = {"edge": "%s-%s" % (e["a"], e["b"]),
               "sample_categories": cats,
               "non_formboard_samples": len(non_form)}
        edge_rows.append(row)
        if non_form:
            bad_edges.append(row)
    return {"tile": tile, "nodes_total": len(node_rows),
            "nodes_not_formboard": bad_nodes,
            "edges_total": len(edge_rows),
            "edges_with_non_formboard_samples": bad_edges,
            "nodes": node_rows, "edges": edge_rows}


def tile_overlay(tile, T, zones_tile, risks_tile, truth_rows, out_path):
    """tile放大叠加图：孔位小表框（蓝）+风险框（黄）+真值节点（绿点）。"""
    full = L.load_gray(T["work"] / ("%s_full_8px.png" % T["prefix"]))
    img = Image.fromarray(cv2.cvtColor(full, cv2.COLOR_GRAY2RGB))
    d = ImageDraw.Draw(img)
    for z in zones_tile:
        x, y, w, h = z["bbox_px"]
        d.rectangle([x, y, x + w, y + h], outline=(0, 0, 255), width=3)
        d.text((x + 4, y + 3), "%s cavity" % z["zone_id"], fill=(0, 0, 255))
    for r in risks_tile:
        x, y, w, h = r["bbox_px"]
        d.rectangle([x, y, x + w, y + h], outline=(255, 200, 0), width=3)
    x1, y1, x2, y2 = T["bbox"]
    ppu = config.PX_PER_UNIT
    for n in truth_rows["nodes"]:
        px, py = (n["x"] - x1) * ppu, (y2 - n["y"]) * ppu
        col = (0, 180, 0) if n["category"] == L.CAT_FORMBOARD else (255, 0, 0)
        d.ellipse([px - 8, py - 8, px + 8, py + 8], outline=col, width=3)
        d.text((px + 10, py - 6), n["label"], fill=col)
    img.save(str(out_path))
    return out_path


def main():
    t0 = time.time()
    full_ov, geom_ov, ov_meta = ensure_overview()

    zones, ov_info = L.analyze_overview(
        full_ov, geom_ov, config.OVERVIEW_BBOX, config.OVERVIEW_PX_PER_UNIT)
    print("overview zones:", len(zones), flush=True)
    for z in zones:
        print(" ", z["zone_id"], z["category"], z["bbox_drawing"],
              "area", z["area_units2"], "conf", z["confidence"], flush=True)

    risk_zones = []
    rid = [0]
    tile_results = {}
    for tile, T in TILES.items():
        geom_g = L.load_gray(T["work"] / ("%s_geom_8px.png" % T["prefix"]))
        full_g = L.load_gray(T["work"] / ("%s_full_8px.png" % T["prefix"]))
        ppu = config.PX_PER_UNIT
        h_px = geom_g.shape[0]
        cav = L.detect_cavity_tables(geom_g, full_g, ppu)
        tile_zones = []
        for (x, y, w, h, ev) in cav:
            zid = "Z%03d" % (len(zones) + 1)
            z = {"zone_id": zid, "category": L.CAT_CAVITY,
                 "category_cn": L.CAT_CN[L.CAT_CAVITY], "scope": tile,
                 "bbox_px": [x, y, w, h],
                 "bbox_drawing": L._rect_px_to_drawing(T["bbox"], ppu,
                                                       (x, y, w, h), h_px),
                 "area_units2": round(w * h / (ppu ** 2), 1),
                 "confidence": L._zone_confidence(L.CAT_CAVITY, ev),
                 "evidence": ev, "status": "候选"}
            zones.append(z)
            tile_zones.append(z)
        # 风险区：孔位小表 + 映射进tile的大表/标题区
        big_rects, _ = L.zones_for_tile({"zones": zones}, T["bbox"], ppu,
                                        geom_g.shape)
        risks = L.tile_risk_zones(geom_g, big_rects, ppu)
        risks_tile = []
        for r in risks:
            rid[0] += 1
            rec = {"risk_id": "RISK%03d" % rid[0], "scope": tile,
                   "bbox_px": r["bbox_px"],
                   "bbox_drawing": L._rect_px_to_drawing(
                       T["bbox"], ppu, tuple(r["bbox_px"]), h_px),
                   "reason": r["reason"], "path_px": r["path_px"],
                   "status": "未确认"}
            risk_zones.append(rec)
            risks_tile.append(rec)
        tile_results[tile] = {"cavity_zones": tile_zones,
                              "risks": risks_tile}
        print(tile, "cavity:", len(tile_zones), "risks:", len(risks_tile),
              flush=True)

    # 去重：tile内概览级孔位小表被tile级（8px/单位，更精细）取代
    def _intersects(a, b):
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])

    tile_bboxes = [list(T["bbox"]) for T in TILES.values()]
    kept_zones, n_superseded = [], 0
    for z in zones:
        if z["scope"] == "overview" and z["category"] == L.CAT_CAVITY and \
                any(_intersects(z["bbox_drawing"], tb) for tb in tile_bboxes):
            n_superseded += 1
            continue
        kept_zones.append(z)
    zones = kept_zones
    print("overview cavity superseded by tile-level:", n_superseded, flush=True)

    layout_doc = {
        "meta": {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source_overview_full": str(full_ov),
            "source_overview_geom": str(geom_ov),
            "overview_bbox_drawing": list(config.OVERVIEW_BBOX),
            "overview_px_per_unit": config.OVERVIEW_PX_PER_UNIT,
            "overview_render": ov_meta,
            "overview_info": ov_info,
            "tiles": {k: {"bbox_drawing": list(v["bbox"]),
                          "px_per_unit": config.PX_PER_UNIT}
                      for k, v in TILES.items()},
            "note": ("纯像素分区（layout.py不读DXF/真值）；区状态=候选、"
                     "风险区状态=未确认，人工确认前下游只许候选拓扑"
                     "（需求R23/R41/R44）"),
        },
        "zones": zones,
        "risk_zones": risk_zones,
    }
    stable = OV_DIR / "layout.json"
    stamped = config.QA_DIR / ("layout_%s.json" % TS)
    for p in (stable, stamped):
        p.write_text(json.dumps(layout_doc, ensure_ascii=False, indent=2),
                     encoding="utf-8")
    print("layout written:", stable, stamped, flush=True)

    # 叠加图：整图（概览全图上画区框）+ 两块放大
    ov_zones = [z for z in zones if z["scope"] == "overview"]
    ov_png = config.QA_DIR / ("layout_overview_%s.png" % TS)
    L.save_zone_overlay(full_ov, ov_zones, ov_png)
    print("overlay:", ov_png, flush=True)

    checks = {}
    for tile, T in TILES.items():
        checks[tile] = truth_check(zones, tile)
        out = config.QA_DIR / ("%s_layout_overlay_%s.png" % (tile, TS))
        tile_overlay(tile, T, tile_results[tile]["cavity_zones"],
                     tile_results[tile]["risks"], checks[tile], out)
        print("overlay:", out, flush=True)
        c = checks[tile]
        print(tile, "truth nodes not formboard:",
              len(c["nodes_not_formboard"]), "/", c["nodes_total"],
              "edges flagged:", len(c["edges_with_non_formboard_samples"]),
              "/", c["edges_total"], flush=True)

    summary = {
        "generated_at": layout_doc["meta"]["generated_at"],
        "zones_by_category": {},
        "risk_zones": risk_zones,
        "truth_checks": {k: {kk: v[kk] for kk in
                             ("nodes_total", "nodes_not_formboard",
                              "edges_total",
                              "edges_with_non_formboard_samples")}
                         for k, v in checks.items()},
        "truth_detail": checks,
        "overlays": {"overview": str(ov_png)},
        "elapsed_s": round(time.time() - t0, 1),
    }
    for z in zones:
        s = summary["zones_by_category"].setdefault(
            z["category"], {"count": 0, "area_units2": 0.0})
        s["count"] += 1
        s["area_units2"] += z["area_units2"]
    sum_p = config.QA_DIR / ("layout_summary_%s.json" % TS)
    sum_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                     encoding="utf-8")
    print("summary:", sum_p, flush=True)
    print("DONE %.1fs" % (time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
