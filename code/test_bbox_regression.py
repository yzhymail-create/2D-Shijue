# -*- coding: utf-8 -*-
"""BBOX 回归测试（ACC-1，2026-12-07）。

根因：bind.px_to_drawing 曾读全局 config.BBOX（tileA 框），批量跑
recognize_tile 没按块设置，导致 65 块节点整体偏移，T_r03_c04 验收 0 分。
修法：换算 bbox 必传（没传就报错），config.BBOX 全局默认值已删。
本文件只用纯函数 + 已存产物文件，快跑，无 Kaggle、无 OCR、无渲染。

运行：PYTHONPATH=.pylibs python3 code/test_bbox_regression.py（exit 0 全绿）
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bind as bind1
import bind2
import config
import eval5

PASS = []


def ok(cond, name, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if (extra and not cond) else ""))


TILEA = tuple(config.TILEA_BBOX)          # (26400, 550, 26800, 850)
R03C04 = (26910.0, 174.0, 27310.0, 474.0)  # T_r03_c04 manifest bbox_drawing
PPU = 8.0

# T1：bbox 不传就报错（防御性断言，入口即停）
for fn, args in (
        (lambda: bind1.px_to_drawing(100, 100, PPU), ()),
        (lambda: bind1.build_entities({"logical_nodes": [], "arcs": []}, [], PPU), ()),
        (lambda: bind2.build_entities2({"logical_nodes": [], "arcs": []}, [], PPU), ()),
        (lambda: eval5.evaluate_spec({"nodes": [], "segments": [], "on_segment": [],
                                      "ocr_classified": []}, "nope.json", PPU), ()),
):
    try:
        fn(*args)
        ok(False, "T1 %s 不传 bbox 应报错" % fn.__name__)
    except ValueError as e:
        ok("bbox" in str(e), "T1 %s 不传 bbox 报错" % fn.__name__, str(e))

# T2：同一像素，两块框换算结果必须不同，差值正好是框原点差（ACC-1 反例）
a = bind1.px_to_drawing(1600, 1200, PPU, TILEA)
b = bind1.px_to_drawing(1600, 1200, PPU, R03C04)
ok(abs((b[0] - a[0]) - 510.0) < 1e-9 and abs((b[1] - a[1]) + 376.0) < 1e-9,
   "T2 两块换算差 (+510,-376)", (a, b))

# T3：角点映射进框（左上像素 -> 框左上，右下像素 -> 框右下）
ok(bind1.px_to_drawing(0, 0, PPU, R03C04) == (26910.0, 474.0), "T3 左上角点进框")
ok(bind1.px_to_drawing(3200, 2400, PPU, R03C04) == (27310.0, 174.0), "T3 右下角点进框")

# T4：显式传框后，build_entities2 节点 drawing_xy 落在框内（合成最小输入）
tr = {"logical_nodes": [
    {"key": ("L", 0), "kind": "J", "y": 1200.0, "x": 1600.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []},
    {"key": ("L", 1), "kind": "J", "y": 1200.0, "x": 1700.0,
     "n_junction_px": 1, "diameter_px": 4.0, "member_clusters": []}],
    "arcs": [{"pixels": [(1200, x) for x in range(1600, 1701)],
              "keys": [("L", 0), ("L", 1)], "n_px": 101, "spur": False}]}
ent = bind2.build_entities2(tr, [], PPU, bbox=R03C04,
                            topology_kind="候选拓扑（未确认语义）")
inside = all(R03C04[0] - 1 <= n["drawing_xy"][0] <= R03C04[2] + 1
             and R03C04[1] - 1 <= n["drawing_xy"][1] <= R03C04[3] + 1
             for n in ent["nodes"])
ok(len(ent["nodes"]) == 2 and inside, "T4 合成两节点落在 R03C04 框内",
   [n["drawing_xy"] for n in ent["nodes"]])

# T5：65 块已存 params.json 节点必须落在各自框内（ACC-1 守门；重跑前会失败）
# 2026-12-08 冷读 Y-2 + Gimi 建议加固：①去掉 break，收集该块全部越界
# 节点再报；②自框校验（params 自记框须等于 manifest 框、tile 须等于块
# 号，防错拷邻块文件——相邻块重叠 60 单位）；③steps 全齐（8 步名都在、
# program_status 已记录，证明该块真跑过，不是空文件）；④对象框入框。
ROOT = Path(__file__).resolve().parent.parent
man = json.loads((ROOT / "qa" / "tiles" / "manifest.json").read_text(encoding="utf-8"))
EXPECTED_STEPS = ["S1", "S2", "S2b", "S4", "S5+S6", "S5b", "S6b-formal",
                  "S6b-candidate"]
bad_tiles, checked, n_nodes, n_objects, empty_tiles = [], 0, 0, 0, []
for t in man["tiles"]:
    tid = t["tile_id"]
    bbox = t["bbox_drawing"]
    pj = ROOT / "qa" / "tiles" / tid / "params.json"
    if not pj.is_file():
        bad_tiles.append((tid, "缺 params.json"))
        continue
    params = json.loads(pj.read_text(encoding="utf-8"))
    checked += 1
    if params.get("bbox_drawing") != bbox:
        bad_tiles.append((tid, "自记框 %s 不等于 manifest 框 %s"
                          % (params.get("bbox_drawing"), bbox)))
    if params.get("tile") != tid:
        bad_tiles.append((tid, "自记 tile %s 不等于块号 %s"
                          % (params.get("tile"), tid)))
    have_steps = {s["step"]: s.get("program_status")
                  for s in params.get("steps", [])}
    missing = [s for s in EXPECTED_STEPS
               if s not in have_steps or not have_steps[s]]
    if missing:
        bad_tiles.append((tid, "steps 缺 %s" % missing))
    tile_nodes = 0
    for tag in ("formal_topology", "candidate_topology"):
        for n in params.get(tag, {}).get("nodes", []):
            n_nodes += 1
            tile_nodes += 1
            x, y = n["drawing_xy"]
            if not (bbox[0] - 1 <= x <= bbox[2] + 1 and bbox[1] - 1 <= y <= bbox[3] + 1):
                bad_tiles.append((tid, "%s %s drawing_xy=%s 框外 bbox=%s"
                                  % (tag, n["machine_id"], n["drawing_xy"], bbox)))
    for o in params.get("objects", []):
        n_objects += 1
        b = o.get("bbox_drawing")
        if b and not (bbox[0] - 1 <= b[0] and bbox[1] - 1 <= b[1]
                      and b[2] <= bbox[2] + 1 and b[3] <= bbox[3] + 1):
            bad_tiles.append((tid, "对象 %s bbox_drawing=%s 框外 bbox=%s"
                              % (o.get("object_id"), b, bbox)))
    if tile_nodes == 0:
        empty_tiles.append(tid)
ok(not bad_tiles, "T5 65 块节点/对象全落在各自框内（65 块中有 params.json %d 块，共 %d 节点、%d 对象；0 节点块 %d 个，只报数不判 fail；缺文件也算 fail；越界记录共 %d 条，只打印前 5 条）" % (checked, n_nodes, n_objects, len(empty_tiles), len(bad_tiles)),
   bad_tiles[:5])

failed = [n for n, p in PASS if not p]
print("== %d/%d passed ==" % (len(PASS) - len(failed), len(PASS)))
sys.exit(1 if failed else 0)
