# -*- coding: utf-8 -*-
"""通道恢复整改入口（2026-12-03，GPT 综合审核 P0）。

练习2 的通道接续是"最近欧氏距离配对+直线补线"，CZ03/CZ04 零接续、
CZ05/CZ07 单侧未接（核验见 docs/GPT综合审核_核验与答复草案_20261203.md）。
本入口在练习2 全链（卡扣成区+标记擦除+骨架+眼圈节点候选）之上重做
通道恢复：

1. 每区建边界交点清单：挖区后贴区骨架端点（断口桩）+ 原骨架穿界点
   （entry_exit），每交点稳定 ID、原图位置、切线方向、区外弧长、弧
   终点归属（端点/分支/图边），并分类：路径进出桩 / 卡扣笔画桩
   （弧长与弧终点距区双判据，参数在 config CHANNEL_*）。
2. 配对按方向连续+共线（切线反向+垂距），不以最近距离为唯一依据；
   唯一最优才补线，配不准/多候选标待确认不补线；单侧桩标阻断。
3. 路径未被区切断的区（眼圈在区外、环骨架连通）明确标"未切断，
   无需接续"，不把零补线说成未恢复。
4. 恢复后核连通分量/端点数（区窗口内，补线前后对照）。
5. 节点候选双存：实体中心（小圆圆心）与线穿过处（路径桩坐标+
   配对关系）分开字段（用户 2026-12-03 定：节点坐标取圆心）。

不跑 OCR/命名/长度/拓扑（语义门控未开，只报观察+计数）。
参数全在 config.py。真值不许改，本入口不读真值。

2026-12-03 GPT 第三轮整改：同路判定改 find_path_via_zone（返回
有序路径+弧证据，特殊点收紧，多路线待确认）；候选配对显式枚举
+唯一性筛选；补线沿真实路径画（弦线只许实测垂距达标时简化）；
桩分类三分类（path/clip_stroke/pending，临界带不强制二分）；
运行 JSON 带 code_version 与 config_snapshot。
2026-12-03 GPT 第三轮复核整改：多路径检测加边排除验证（arc_seq
≤2 不再漏检）；弦线简化三判据（垂距+长弦比+投影单调，阈值在
config）；溯源字段（完整 SHA/输入与配置哈希/命令/依赖版本/起
止时间/退出码/输出清单哈希）。
2026-12-05 补边界接续数据 R53 五项（boundary_continuation 字段：
整图坐标范围/变换/边界进出候选/边界附近线段节点运行内唯一
ID/重叠区对象来源块清单），最终骨架另存 PNG，manifest 条目
回写摘要；只记录不改识别结果。
用法：python3 run_channel_fix.py [--tile tileA]
（开发机本地依赖在项目上级 .pylibs 时自动加入；也可用环境变量
HARNESS_LOCAL_LIBS 指定；Windows 干净环境按 requirements.txt 安装。）
"""
import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime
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

import cv2
import numpy as np
from skimage.morphology import skeletonize

import config
import objects as objects_mod
import skel_utils
import stitch_eligibility
import trace_tile
import zone

BBOX = config.BBOX  # tileA（与 config 同值，只在 config 定义）
# 练习1同口径结果（practice1_20261202_135527.json counts_after）
PRACTICE1 = {"endpoints_deg1": 22, "junction_px_deg3": 235,
             "skeleton_px": 13085, "foreground_px": 17502}
ZOOM_CZ34_PX = (700, 850, 1300, 1100)  # CZ03/CZ04 放大区（像素 x1,y1,x2,y2）

# 块规格（2026-12-03 GPT v2 整改第5项泛化：入口参数化，默认 tileA
# 与旧口径逐字一致；val 与分块 T_rXX_cXX 同链零调参）
TILE_SPECS = {
    "tileA": {"bbox": (26400.0, 550.0, 26800.0, 850.0),
              "work": "work_tileA", "geom": "tileA_geom_8px.png"},
    "val": {"bbox": (26800.0, 550.0, 27200.0, 850.0),
            "work": "work_val", "geom": "val_geom_8px.png"},
}


def get_code_version():
    """取当前 git HEAD 完整 SHA，返回 (sha, error)。

    成功：sha 为 40 位十六进制（小写规范化，校验定义在
    stitch_eligibility.normalize_sha40）、error=None。
    失败（非 git 环境/命令失败/输出非 40 位 SHA）：sha=""、
    error 为原因串——绝不回退 "unknown" 之类可通过非空校验
    的假版本（GPT 第三轮复审 P1-04）；调用方把 error 写进
    provenance.version_error，eligibility 门禁必然拦截
    （code_version 空=incomplete，version_error 非空=blocked）。
    """
    try:
        r = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent.parent),
             "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10)
        sha = stitch_eligibility.normalize_sha40(r.stdout.strip())
        if r.returncode == 0 and sha:
            return sha, None
        return "", ("git rev-parse HEAD 失败或输出非 40 位十六进制 "
                    "SHA: rc=%s stdout=%r stderr=%r"
                    % (r.returncode, r.stdout.strip(),
                       r.stderr.strip()))
    except Exception as e:
        return "", ("git rev-parse HEAD 异常: %s: %s"
                    % (type(e).__name__, e))


def tile_spec(name):
    if name in TILE_SPECS:
        return TILE_SPECS[name]
    man = json.loads((config.QA_DIR / "tiles" / "manifest.json")
                     .read_text(encoding="utf-8"))
    for t in man["tiles"]:
        if t["tile_id"] == name:
            return {"bbox": tuple(t["bbox_drawing"]),
                    "work": "work_%s" % name,
                    "geom": Path(t["images"]["geom"]).name,
                    "geom_path": t["images"]["geom"]}
    # R54 偏移块（qa/tiles_offset/manifest.json，块号 T2_*）
    off_path = config.QA_DIR / "tiles_offset" / "manifest.json"
    if off_path.exists():
        man2 = json.loads(off_path.read_text(encoding="utf-8"))
        for t in man2["tiles"]:
            if t["tile_id"] == name:
                return {"bbox": tuple(t["bbox_drawing"]),
                        "work": "work_%s" % name,
                        "geom": Path(t["images"]["geom"]).name,
                        "geom_path": t["images"]["geom"]}
    raise SystemExit("未知块: %s" % name)


def skel_counts(fg):
    skel = skeletonize(fg > 0).astype(np.uint8) * 255
    deg = trace_tile.neighbor_degree(skel)
    return skel, {
        "foreground_px": int((fg > 0).sum()),
        "skeleton_px": int((skel > 0).sum()),
        "junction_px_deg3": int(((deg >= 3) & (skel > 0)).sum()),
        "endpoints_deg1": int(((deg == 1) & (skel > 0)).sum()),
    }


def unit(v):
    n = float(np.hypot(v[0], v[1]))
    return (v[0] / n, v[1] / n) if n > 0 else (0.0, 0.0)


def tangent_of(path):
    """切线：路径点列起点指向第 CHANNEL_TANGENT_PX 个点（沿弧离开区）。"""
    if len(path) < 2:
        return (0.0, 0.0)
    p0 = path[0]
    p1 = path[min(config.CHANNEL_TANGENT_PX, len(path) - 1)]
    return unit((p1[1] - p0[1], p1[0] - p0[0]))  # (dx, dy)


def classify_stub(arc_len, end_dist):
    """路径桩/卡扣笔画桩分类（三分类，GPT 第三轮 P0-3）。

    path：弧长或终点距区达标（原双判据）；clip_stroke：弧长与
    距区同时低于笔画上限；两者之间为临界带 → pending，不强制
    二分（不配对、也不作笔画排除弧）。阈值在 config CHANNEL_*，
    真值集见 code/truth_stubs.json。"""
    if arc_len >= config.CLIP_CHANNEL_MIN_ARC_PX or \
            end_dist >= config.CHANNEL_STUB_END_FAR_PX:
        return "path"
    if arc_len < config.CHANNEL_STUB_STROKE_ARC_MAX_PX and \
            end_dist < config.CHANNEL_STUB_STROKE_DIST_MAX_PX:
        return "clip_stroke"
    return "pending"


def pair_score(a, b):
    """局部配对分 local_pair_score [0,1]；不达标返回 None。

    直通线证据：两桩切线近反向（各自沿弧离开区），且一桩落在另一
    桩切线延长线附近（垂距小）。不以欧氏距离为依据。

    公式（GPT R54 复审 P1-5，阈值在 config）：
      dev = 两桩切线反向角度差（度，0=完美反向）
      perp_max = 两桩互落对方切线延长线的垂距最大值（px）
      score = 0.5*(1 - dev/CHANNEL_PAIR_ANGLE_MAX_DEG)
            + 0.5*(1 - perp_max/CHANNEL_PAIR_PERP_MAX_PX)
    dev>CHANNEL_PAIR_ANGLE_MAX_DEG(30°) 或
    perp_max>CHANNEL_PAIR_PERP_MAX_PX(24px) 返回 None。
    score=1.0 仅表示 dev=0 且 perp_max=0，是单块内两桩的局部
    几何分；禁止解释为跨块身份置信度或全图接续置信度。"""
    ta, tb = a["tangent"], b["tangent"]
    if ta == (0.0, 0.0) or tb == (0.0, 0.0):
        return None
    cosang = max(-1.0, min(1.0, -(ta[0] * tb[0] + ta[1] * tb[1])))
    dev = math.degrees(math.acos(cosang))  # 0=完美反向
    if dev > config.CHANNEL_PAIR_ANGLE_MAX_DEG:
        return None
    pa = np.array([a["x"], a["y"]], dtype=float)
    pb = np.array([b["x"], b["y"]], dtype=float)

    def perp(p, q, t):
        v = q - p
        return abs(v[0] * t[1] - v[1] * t[0])

    perp_max = max(perp(pa, pb, ta), perp(pb, pa, tb))
    if perp_max > config.CHANNEL_PAIR_PERP_MAX_PX:
        return None
    score = 0.5 * (1 - dev / config.CHANNEL_PAIR_ANGLE_MAX_DEG) + \
        0.5 * (1 - perp_max / config.CHANNEL_PAIR_PERP_MAX_PX)
    sc = round(float(score), 3)
    # score 保留旧字段名兼容既有产物；local_pair_score 为正式名，
    # score_scope 标明只许作局部几何分（GPT R54 复审 P1-5）。
    return {"score": sc, "local_pair_score": sc,
            "score_scope": config.LOCAL_PAIR_SCORE_SCOPE,
            "score_components": {
                "angle_term": round(1 - dev / config.CHANNEL_PAIR_ANGLE_MAX_DEG, 3),
                "perp_term": round(1 - perp_max / config.CHANNEL_PAIR_PERP_MAX_PX, 3),
                "angle_max_deg": config.CHANNEL_PAIR_ANGLE_MAX_DEG,
                "perp_max_px": config.CHANNEL_PAIR_PERP_MAX_PX},
            "angle_dev_deg": round(dev, 1),
            "perp_px": round(float(perp_max), 1)}


def window_stats(skel, deg, win):
    """窗口内骨架连通分量数与端点数。"""
    x1, y1, x2, y2 = win
    sub = (skel[y1:y2, x1:x2] > 0).astype(np.uint8)
    n, _ = cv2.connectedComponents(sub, connectivity=8)
    eps = int(((deg[y1:y2, x1:x2] == 1) & (sub > 0)).sum())
    return {"components": int(n - 1), "endpoints": eps}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tile", default="tileA")
    args = ap.parse_args()
    spec = tile_spec(args.tile)
    tile_name = args.tile
    bbox = spec["bbox"]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    config.BBOX = bbox
    config.WORK_DIR = config.QA_DIR / spec["work"]
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    ppu = config.PX_PER_UNIT
    x1, y1, x2, y2 = bbox
    H_img = None

    geom_path = spec.get("geom_path") or str(config.WORK_DIR / spec["geom"])
    gg = cv2.imread(str(geom_path), cv2.IMREAD_GRAYSCALE)
    assert gg is not None, "缺 %s，先跑渲染" % geom_path
    H_img, W_img = gg.shape
    # 运行记录带代码版本与参数快照（GPT 第三轮 P0-3/P1-2：阈值、
    # 配置、代码版本随每次运行保存）。溯源（GPT 第三轮复核 §5）：
    # code_version 写完整 40 位本地 SHA（旧版短 SHA 在远程不可
    # 解析）；本地→远程提交映射见 docs/提交映射表_本地远程.md；
    # 输入/配置哈希、命令、依赖版本、起止时间、退出码、输出清
    # 单哈希一并入 JSON（provenance 字段，收尾时补齐 outputs）。
    import hashlib
    import platform
    import subprocess

    def _sha256_file(p):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    # P1-04：取不到有效 SHA 时 code_version 置空 + provenance
    # 记 version_error（见 get_code_version），不写 "unknown"。
    code_version, version_error = get_code_version()
    config_snapshot = {
        k: v for k, v in sorted(vars(config).items())
        if k.startswith(("CHANNEL_", "CLIP_CHANNEL", "BOUNDARY_"))
        and isinstance(v, (int, float, str))}
    # P2-01（GPT 第五轮）：input_geom_path 写相对项目根的
    # POSIX 路径（旧版写原机绝对路径，异地 checkout 全
    # blocked）；geom 不在项目根内直接报错，不写不可移植路径。
    try:
        geom_rel = Path(geom_path).resolve().relative_to(
            config.ROOT.resolve()).as_posix()
    except ValueError:
        raise ValueError("input geom 不在项目根内，拒绝写入不可"
                         "移植路径: %s" % geom_path)
    provenance = {
        "code_version_full_sha": code_version,
        "version_error": version_error,
        "code_version_note": "本地 git 完整 SHA；远程提交映射见 "
                             "docs/提交映射表_本地远程.md",
        "input_geom_path": geom_rel,
        "input_geom_sha256": _sha256_file(geom_path),
        "config_py_sha256": _sha256_file(
            Path(__file__).resolve().parent / "config.py"),
        "config_snapshot_sha256": hashlib.sha256(json.dumps(
            config_snapshot, sort_keys=True).encode("utf-8")).hexdigest(),
        # command 仅供审计显示（P2-01 顺查）：含调用时 argv
        # 原文，不用于复现读取，门禁不消费此字段。
        "command": "python3 " + " ".join(sys.argv),
        "command_note": "仅供审计显示，不用于复现/读取",
        "python_version": platform.python_version(),
        "deps": {"cv2": cv2.__version__, "numpy": np.__version__,
                 "skimage": __import__("skimage").__version__},
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "finished_at": None,
        "exit_code": None,
        "outputs": [],
    }
    out = {"tile": tile_name, "ts": ts, "run_id": "channel_fix_%s" % ts,
           "scope": "通道恢复整改：练习2全链+边界交点清单/方向配对/连通核对/节点双存，无OCR/命名/长度/拓扑（第三轮：有序路径证据/沿路径补线/桩三分类）",
           "code_version": code_version,
           "config_snapshot": config_snapshot,
           "provenance": provenance,
           "practice1": PRACTICE1 if tile_name == "tileA" else None}

    # ---- 练习2 全链（分区/对象/卡扣成区/眼圈/标记擦除/挖区骨架）----
    lay = zone.load_layout(config.QA_DIR / "work_overview" / "layout.json")
    rects, _ = zone.tables_from_layout(lay, bbox, ppu, gg.shape)
    table_mask = zone.make_mask(gg.shape, rects)
    obj_list, corridor_mask, anchor_list, obj_stats = \
        objects_mod.detect_objects(gg, table_mask, lay, bbox, ppu, scale=1.0)
    zones, zone_mask, fg, skel0 = objects_mod.detect_clip_detail_zones(
        gg, corridor_mask, scale=1.0)
    clip_nodes, best_by_zone = objects_mod.detect_clip_eyelet_nodes(
        fg, zones, bbox, ppu, scale=1.0)
    zones_with_node = {nd["zone_id"] for nd in clip_nodes}
    out["clip_zones_without_node"] = [
        {"zone_id": z["zone_id"],
         "best_coverage": best_by_zone.get(z["zone_id"])}
        for z in zones if z["zone_id"] not in zones_with_node]
    iso, main_id, lab = objects_mod.classify_isolated_components(
        fg, skel0, scale=1.0)
    erase_mask = np.zeros(gg.shape, dtype=np.uint8)
    for c in iso:
        if c["erase"]:
            erase_mask[lab == c["comp_id"]] = 255
    practice_mask = cv2.bitwise_or(
        cv2.bitwise_or(corridor_mask, zone_mask), erase_mask)
    fg2 = trace_tile.binarize(gg, mask=practice_mask)
    fg2, n_removed2 = trace_tile.remove_small(fg2, config.MIN_COMPONENT_PX)
    skel_cut = skeletonize(fg2 > 0).astype(np.uint8) * 255
    deg_cut = trace_tile.neighbor_degree(skel_cut)
    deg0 = trace_tile.neighbor_degree(skel0)
    # 原骨架弧段表（GPT v2 P0-1）：断口桩绑定原始弧 ID，配对硬约束
    arc_map0, arcs0 = skel_utils.build_arc_table(skel0, deg0)

    def stub_arc_id(yy, xx):
        aid = int(arc_map0[yy, xx])
        if aid >= 1:
            return aid
        # 桩落在特殊点时看 3x3 邻接弧：多候选弧时返回 None
        # （拒配方向安全，自家审查 G-3；旧版取栅格序首个可能绑错）
        cands = set()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                qy, qx = yy + dy, xx + dx
                if 0 <= qy < arc_map0.shape[0] and \
                        0 <= qx < arc_map0.shape[1] and \
                        int(arc_map0[qy, qx]) >= 1:
                    cands.add(int(arc_map0[qy, qx]))
        return cands.pop() if len(cands) == 1 else None

    # 同路硬约束已抽到 skel_utils.same_path_via_zone（自家审查
    # Y-1：生产函数须可导入、被测试直测；Y-2：区内排除卡扣
    # 笔画弧防借笔画过桥）。
    out["counts_before_channels"] = {
        "foreground_px": int((fg2 > 0).sum()),
        "skeleton_px": int((skel_cut > 0).sum()),
        "junction_px_deg3": int(((deg_cut >= 3) & (skel_cut > 0)).sum()),
        "endpoints_deg1": int(((deg_cut == 1) & (skel_cut > 0)).sum())}

    # 补线前连通分量（全图，桩归属用）
    _ncomp, comp_lab = cv2.connectedComponents(
        (skel_cut > 0).astype(np.uint8), connectivity=8)
    # 每区独立掩膜
    _nz, zone_lab, _zs, _zc = cv2.connectedComponentsWithStats(
        (zone_mask > 0).astype(np.uint8), connectivity=8)
    ey, ex = np.nonzero((deg_cut == 1) & (skel_cut > 0))
    all_eps = [(int(yy), int(xx)) for yy, xx in zip(ey.tolist(), ex.tolist())]

    def px_to_drawing(px, py):
        return [round(x1 + px / ppu, 1), round(y2 - py / ppu, 1)]

    channels = []
    drawn_lines = []  # 补线折线点列 [(x,y)...]（内部记录，叠加图不画）
    zone_results = {}
    for z in zones:
        bx, by, bw, bh = z["bbox_px"]
        zid = int(zone_lab[by + bh // 2, bx + bw // 2])
        zmask = (zone_lab == zid)
        dist_z = cv2.distanceTransform(
            (~zmask).astype(np.uint8), cv2.DIST_L2, 5)
        win = (max(bx - config.CHANNEL_VERIFY_PAD_PX, 0),
               max(by - config.CHANNEL_VERIFY_PAD_PX, 0),
               min(bx + bw + config.CHANNEL_VERIFY_PAD_PX, W_img),
               min(by + bh + config.CHANNEL_VERIFY_PAD_PX, H_img))
        before = window_stats(skel_cut, deg_cut, win)
        # 窗口内连通分量（connected_pairs 与 continuity_check 同口径，
        # 防全图主网绕远路假连通）
        wy0w, wy1w, wx0w, wx1w = win[1], win[3], win[0], win[2]
        _wnw, wlab_win = cv2.connectedComponents(
            (skel_cut[wy0w:wy1w, wx0w:wx1w] > 0).astype(np.uint8),
            connectivity=8)

        # ---- 交点清单 A：挖区后贴区端点（断口桩）----
        inventory = []
        sr = config.CLIP_CHANNEL_ZONE_SEARCH_PX
        for (yy, xx) in all_eps:
            y0, y1w = max(yy - sr, 0), min(yy + sr + 1, H_img)
            x0, x1w = max(xx - sr, 0), min(xx + sr + 1, W_img)
            if not zmask[y0:y1w, x0:x1w].any():
                continue
            tr = skel_utils.trace_arc_ordered(
                skel_cut, deg_cut, (yy, xx),
                cap=config.CHANNEL_WALK_CAP_PX)
            side = max(tr["sides"], key=lambda s: s["length"])
            n, et, end, path = side["length"], side["end_type"], \
                side["end"], side["path"]
            end_dist = float(dist_z[end[0], end[1]])
            aid = stub_arc_id(yy, xx)
            arc_other = None
            if aid is not None and aid in arcs0:
                a0 = arcs0[aid]
                arc_other = {"end_a": list(a0["end_a"][::-1])
                             if a0["end_a"] else None,
                             "end_b": list(a0["end_b"][::-1])
                             if a0["end_b"] else None,
                             "orig_arc_len_px": a0["length"]}
            inventory.append({
                "id": "%s-X%02d" % (z["zone_id"], len(inventory) + 1),
                "kind": "cut_endpoint",
                "x": xx, "y": yy,
                "drawing": px_to_drawing(xx, yy),
                "tangent": [round(v, 3) for v in tangent_of(path)],
                "arc_len_px": int(n),
                "arc_end_type": et,
                "arc_end_px": [int(end[1]), int(end[0])],
                "arc_end_dist_to_zone_px": round(end_dist, 1),
                "orig_arc_id": aid,
                "orig_arc": arc_other,
                "component": int(comp_lab[yy, xx]),
                "window_component": int(wlab_win[yy - wy0w, xx - wx0w])
                if (wy0w <= yy < wy1w and wx0w <= xx < wx1w) else -1,
                "class": classify_stub(n, end_dist),
            })
        # ---- 交点清单 B：原骨架穿界点（entry_exit，区外弧分类）----
        crossings = []
        for (px_, py_) in z["entry_exit_px"]:
            sx, sy = int(round(px_)), int(round(py_))
            best = None
            for r in range(0, config.CHANNEL_CROSS_SEARCH_PX):
                ys_, xs_ = np.nonzero(
                    skel0[max(sy - r, 0):sy + r + 1,
                          max(sx - r, 0):sx + r + 1] > 0)
                if len(xs_):
                    best = (int(ys_[0]) + max(sy - r, 0),
                            int(xs_[0]) + max(sx - r, 0))
                    break
            if best is None:
                crossings.append({"x": px_, "y": py_,
                                  "class": "no_skeleton_nearby"})
                continue
            tr = skel_utils.trace_arc_ordered(
                skel0, deg0, best, cap=config.CHANNEL_WALK_CAP_PX,
                blocked=zmask)
            _side = max(tr["sides"], key=lambda s: s["length"])
            # 区外一侧弧长（与清单 A 同口径；自家审查 G-4：旧版用
            # total_length 双侧合计，穿界点在沿界线上时弧长虚增）
            n, et, end, path = _side["length"], _side["end_type"], \
                _side["end"], _side["path"]
            end_dist = float(dist_z[end[0], end[1]])
            link = None
            for it in inventory:
                if abs(it["x"] - px_) <= config.CHANNEL_LINK_TOL_PX \
                        and abs(it["y"] - py_) <= config.CHANNEL_LINK_TOL_PX:
                    link = it["id"]
                    break
            crossings.append({
                "x": px_, "y": py_, "outside_arc_px": int(n),
                "arc_end_type": et,
                "arc_end_dist_to_zone_px": round(end_dist, 1),
                "class": classify_stub(n, end_dist),
                "linked_cut_endpoint": link})

        path_stubs = [it for it in inventory if it["class"] == "path"]
        clip_stubs = [it for it in inventory
                      if it["class"] == "clip_stroke"]
        pending_stubs = [it for it in inventory
                         if it["class"] == "pending"]
        pairs = []
        pending = []
        zone_candidates = []
        status = None
        # 已连通的路径桩对（窗口内同分量才算区外已连通，与
        # continuity_check 同口径；全图分量会绕主干远路假连通）
        connected_pairs = []
        for i in range(len(path_stubs)):
            for j in range(i + 1, len(path_stubs)):
                wi = path_stubs[i]["window_component"]
                wj = path_stubs[j]["window_component"]
                if wi > 0 and wi == wj:
                    connected_pairs.append(
                        [path_stubs[i]["id"], path_stubs[j]["id"]])
        connected_ids = {pid for pr in connected_pairs for pid in pr}
        remaining = [it for it in path_stubs if it["id"] not in connected_ids]

        if len(path_stubs) == 0:
            # 无路径桩：核眼圈环带连通性（路径是否经环骨架连通）
            nd = next((c for c in clip_nodes
                       if c["zone_id"] == z["zone_id"]), None)
            cont = None
            if nd is not None:
                cx, cy, rr = nd["cx"], nd["cy"], int(nd["r_px"])
                # 窗口内分量（防全图主网绕远路假连通）：眼圈环带
                # (r+8~r+30) 内骨架按四象限扇区分组，对侧扇区
                # (0&2 或 1&3) 在窗口内同分量才算路径经环连通；
                # 带内卡扣笔画碎片分量不影响判定。
                wy0, wy1 = win[1], win[3]
                wx0, wx1 = win[0], win[2]
                sub = (skel_cut[wy0:wy1, wx0:wx1] > 0).astype(np.uint8)
                _wn, wlab = cv2.connectedComponents(sub, connectivity=8)
                yy_g, xx_g = np.mgrid[wy0:wy1, wx0:wx1]
                d = np.hypot(xx_g - cx, yy_g - cy)
                band = (sub > 0) & (d >= rr + 8) & (d <= rr + 30)
                bys, bxs = np.nonzero(band)
                sector_comps = {0: set(), 1: set(), 2: set(), 3: set()}
                for yy2, xx2 in zip(bys.tolist(), bxs.tolist()):
                    ang = math.degrees(math.atan2(
                        (yy2 + wy0) - cy, (xx2 + wx0) - cx)) % 360
                    sector_comps[int(ang // 90)].add(int(wlab[yy2, xx2]))
                shared = (sector_comps[0] & sector_comps[2]) | \
                    (sector_comps[1] & sector_comps[3])
                # 补强：同分量须在环带外（r+30 以外）也有骨架像素，
                # 证明连到的是伸出环外的线，不只是环本身闭合
                extends = {}
                for c in shared:
                    extends[int(c)] = bool(
                        ((wlab == c) & (d > rr + 30)).any())
                connected = bool(shared) and all(extends.values())
                cont = {"band_skeleton_px": int(band.sum()),
                        "sector_components": {
                            str(k): sorted(v)
                            for k, v in sector_comps.items()},
                        "shared_components": sorted(int(c) for c in shared),
                        "extends_outside_band": extends,
                        "connected": connected}
            if cont and cont["connected"]:
                status = "未切断无需接续（路径经眼圈环骨架在区外连通）"
            else:
                status = "阻断待确认（无路径桩且连通性未证）"
            zone_results[z["zone_id"]] = {
                "continuity_check": cont}
        elif len(remaining) == 0:
            status = "未切断无需接续（路径桩区外已连通）"
        elif len(remaining) == 1:
            st = remaining[0]
            pending.append({"id": st["id"], "reason":
                            "单侧路径桩，区内/图内无对应桩"})
            status = "阻断待确认（单侧路径桩）"
        else:
            # 候选配对显式枚举（GPT 第三轮 P0-1/P0-2）：全部桩对
            # 逐对算同路有序路径+方向/共线分，唯一解才补线，多解
            # 待确认；补线沿真实有序路径画，弦线只许实测垂距达标
            # 时简化。区内排除已分类卡扣笔画桩的弧（自家审查 Y-2：
            # 防一笔笔画在区内触两条平行线借桥误配）。
            clip_arc_ids = {
                it["orig_arc_id"] for it in clip_stubs
                if it.get("orig_arc_id") is not None}
            pool = list(remaining)
            cand_tuples = []
            cand_by_pair = {}
            for i in range(len(pool)):
                for j in range(i + 1, len(pool)):
                    fp = skel_utils.find_path_via_zone(
                        skel0, arc_map0, zmask, pool[i], pool[j],
                        pad=config.CHANNEL_VERIFY_PAD_PX,
                        exclude_arc_ids=clip_arc_ids,
                        alt_dev_tol_px=config.CHANNEL_ALT_ROUTE_DEV_PX,
                        alt_tie_len_px=config.CHANNEL_ALT_TIE_LEN_PX,
                        alt_tie_dev_px=config.CHANNEL_ALT_TIE_DEV_PX)
                    rec = {"from": pool[i]["id"], "to": pool[j]["id"],
                           "same_path_ok": fp["ok"],
                           "alt_route": fp["alt_route"],
                           "alt_max_dev_px": fp["alt_max_dev_px"],
                           "alt_len_px": fp["alt_len_px"],
                           "alt_chord_dev_px": fp["alt_chord_dev_px"],
                           "main_chord_dev_px": fp["main_chord_dev_px"],
                           "path_len_px": len(fp["path"]),
                           "path_arc_ids": fp["path_arc_ids"],
                           "reason": fp["reason"]}
                    if fp["ok"] and fp["path"]:
                        s = pair_score(pool[i], pool[j])
                        if s:
                            rec.update(s)
                            # 弦线简化三判据量测（GPT 第三轮复核
                            # P0-2：垂距+长弦比+投影单调）
                            _ok, _m, _why = skel_utils.chord_simplify_ok(
                                fp["path"],
                                config.CHANNEL_CHORD_MAX_DEV_PX,
                                config.CHANNEL_CHORD_MAX_LEN_RATIO,
                                config.CHANNEL_CHORD_MAX_BACKTRACK_PX,
                                config.CHANNEL_CHORD_MIN_LEN_PX)
                            rec["max_dev_px"] = round(_m["max_dev_px"], 2)
                            rec["len_ratio"] = round(_m["len_ratio"], 3)
                            rec["proj_backtrack_px"] = round(
                                _m["proj_backtrack_px"], 2)
                            rec["chord_ok"] = bool(_ok)
                            rec["draw_reason"] = _why
                            cand_tuples.append((i, j, s["score"]))
                            cand_by_pair[(i, j)] = (fp, s, rec)
                    zone_candidates.append(rec)
            chosen, ambiguous = skel_utils.select_unique_pairs(
                cand_tuples, config.CHANNEL_PAIR_MARGIN)
            chosen_idx = set()
            for (i, j, _sc) in chosen:
                fp, s, rec = cand_by_pair[(i, j)]
                a, b = pool[i], pool[j]
                dev = rec["max_dev_px"]
                pts_xy = [(x, y) for (y, x) in fp["path"]]
                # 弦线只许三判据同达标（垂距+长弦比+投影单调，
                # GPT 第三轮复核 P0-2）；否则沿真实路径画
                if rec["chord_ok"]:
                    cv2.line(fg2, (a["x"], a["y"]), (b["x"], b["y"]),
                             255, config.CLIP_CHANNEL_WIDTH_PX)
                    draw_mode = "chord"
                    drawn_lines.append([(a["x"], a["y"]),
                                        (b["x"], b["y"])])
                else:
                    cv2.polylines(
                        fg2, [np.array(pts_xy, dtype=np.int32)], False,
                        255, config.CLIP_CHANNEL_WIDTH_PX)
                    draw_mode = "path"
                    drawn_lines.append(pts_xy)
                pairs.append({"from": a["id"], "to": b["id"],
                              "status": "已接续",
                              "orig_arc_id": a.get("orig_arc_id"),
                              "orig_arc_id_b": b.get("orig_arc_id"),
                              "path_len_px": len(fp["path"]),
                              "path_arc_ids": fp["path_arc_ids"],
                              "max_dev_px": dev,
                              "len_ratio": rec["len_ratio"],
                              "proj_backtrack_px":
                                  rec["proj_backtrack_px"],
                              "draw_reason": rec["draw_reason"],
                              "draw_mode": draw_mode, **s})
                chosen_idx.add(i)
                chosen_idx.add(j)
            for k in sorted(ambiguous):
                pending.append({"id": pool[k]["id"], "reason":
                                "配对不唯一（多候选），不补线"})
            for k, it in enumerate(pool):
                if k not in chosen_idx and k not in ambiguous:
                    has_cand = any(k in (i, j) for (i, j, _s)
                                   in cand_tuples)
                    pending.append({"id": it["id"], "reason":
                                    "配对后剩余单桩" if has_cand else
                                    "无同路且方向/共线达标的配对"
                                    "（弧ID硬约束）"})
            if pairs and not pending:
                status = "已接续"
            elif pairs:
                status = "部分接续（余待确认）"
            else:
                status = "阻断待确认（配对未达标）"

        # 分类待定桩：不配对、不作笔画排除，逐个登记待确认
        for it in pending_stubs:
            pending.append({"id": it["id"], "reason":
                            "桩分类待定（临界带），不配对、不排除"})
        if pending_stubs and status == "已接续":
            status = "部分接续（余待确认）"

        zr = {"zone_id": z["zone_id"], "bbox_px": z["bbox_px"],
              "inventory_cut_endpoints": inventory,
              "inventory_entry_exit": crossings,
              "path_stubs": [it["id"] for it in path_stubs],
              "clip_stroke_stubs": [it["id"] for it in clip_stubs],
              "pending_stubs": [it["id"] for it in pending_stubs],
              "pair_candidates": zone_candidates,
              "already_connected_pairs": connected_pairs,
              "pairs_drawn": pairs, "pending": pending,
              "status": status,
              "window_before": before,
              "window": list(win)}
        zr.update(zone_results.get(z["zone_id"], {}))
        channels.append(zr)
        zone_results[z["zone_id"]] = zr

    # ---- 补线后骨架与连通核对 ----
    skel2, counts2 = skel_counts(fg2)
    counts2["removed_small"] = int(n_removed2)
    deg2 = trace_tile.neighbor_degree(skel2)
    for zr in channels:
        zr["window_after"] = window_stats(skel2, deg2, tuple(zr["window"]))
    out["channels"] = channels
    out["counts_after"] = counts2
    out["delta_vs_practice1"] = {
        k: counts2[k] - PRACTICE1[k] for k in
        ("endpoints_deg1", "junction_px_deg3", "skeleton_px",
         "foreground_px")} if tile_name == "tileA" else None

    # ---- 节点双存：实体中心 vs 线穿过处/配对关系 ----
    dist_skel = cv2.distanceTransform(
        (skel2 == 0).astype(np.uint8), cv2.DIST_L2, 5)
    dist_orig = cv2.distanceTransform(
        (skel0 == 0).astype(np.uint8), cv2.DIST_L2, 5)
    for nd in clip_nodes:
        d = float(dist_skel[nd["cy"], nd["cx"]])
        d0 = float(dist_orig[nd["cy"], nd["cx"]])
        nd["dist_to_skeleton_px"] = round(d, 1)
        nd["dist_to_skeleton_units"] = round(d / ppu, 2)
        nd["dist_to_orig_skeleton_px"] = round(d0, 1)
        nd["on_path_line_orig"] = bool(
            d0 <= config.CLIP_EYELET_ONLINE_TOL_PX * 1.0)
        nd["in_zone_mask"] = bool(zone_mask[nd["cy"], nd["cx"]] > 0)
        zr = zone_results[nd["zone_id"]]
        nd["entity_center"] = {"cx": nd["cx"], "cy": nd["cy"],
                               "x": nd["x"], "y": nd["y"],
                               "r_px": nd["r_px"],
                               "note": "节点坐标取中心小圆圆心（用户2026-12-03定）"}
        nd["zone_path_crossings"] = zr["path_stubs"]
        nd["path_crossing_points_px"] = [
            [it["x"], it["y"]] for it in zr["inventory_cut_endpoints"]
            if it["class"] == "path"]
        nd["connection_pairs"] = zr["pairs_drawn"]
        nd["continuity_status"] = zr["status"]
    out["clip_eyelet_nodes"] = clip_nodes

    # ---- 边界接续数据 R53 五项（2026-12-05 用户开工令）----
    # ①整图坐标范围（含重叠）②块→整图变换 ③路径在块边界的
    # 进入/离开候选 ④边界附近候选线段与节点的运行内唯一 ID
    # ⑤重叠区内对象的来源块清单。坐标一律整图坐标（图纸单位），
    # 块内像素坐标保留并标明。只记录不改识别结果（counts/区
    # 状态/pairs 不受影响）；最终骨架另存 PNG 供相邻块对位核查
    # （code/check_boundary_alignment.py）。
    arc_map2, arcs2 = skel_utils.build_arc_table(skel2, deg2)
    skel_png = config.WORK_DIR / ("skeleton_final_%s.png" % ts)
    cv2.imwrite(str(skel_png), skel2)
    out["skeleton_final_png"] = skel_png.name

    # R54 偏移块（T2_*）的接续数据以偏移 manifest 为网格口径
    man_path = config.QA_DIR / "tiles" / "manifest.json"
    if tile_name.startswith("T2_"):
        man_path = config.QA_DIR / "tiles_offset" / "manifest.json"
    man_tiles = []
    if man_path.exists():
        man_tiles = json.loads(
            man_path.read_text(encoding="utf-8"))["tiles"]

    def _rect_intersect(a, b):
        ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
        ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
        if ix2 > ix1 and iy2 > iy1:
            return [round(ix1, 1), round(iy1, 1),
                    round(ix2, 1), round(iy2, 1)]
        return None

    def _tiles_containing(dx, dy):
        return [t["tile_id"] for t in man_tiles
                if t["bbox_drawing"][0] <= dx <= t["bbox_drawing"][2]
                and t["bbox_drawing"][1] <= dy <= t["bbox_drawing"][3]]

    # ①整图坐标范围与重叠带（与 manifest 各块 bbox 求交）
    overlap_bands = []
    for t in man_tiles:
        if t["tile_id"] == tile_name:
            continue
        r = _rect_intersect(list(bbox), t["bbox_drawing"])
        if r:
            overlap_bands.append({"tile_id": t["tile_id"],
                                  "overlap_rect_drawing": r})

    # ③边界穿越候选：最终骨架贴图边像素按连通域聚簇
    M = config.BOUNDARY_MARGIN_PX
    band = np.zeros(gg.shape, dtype=np.uint8)
    band[:M, :] = 1
    band[-M:, :] = 1
    band[:, :M] = 1
    band[:, -M:] = 1
    band_skel = ((skel2 > 0) & (band > 0)).astype(np.uint8)
    _nb, blab = cv2.connectedComponents(band_skel, connectivity=8)
    crossings = []
    for cid in range(1, _nb):
        pys, pxs = np.nonzero(blab == cid)
        if len(pxs) == 0:
            continue
        cxp, cyp = float(pxs.mean()), float(pys.mean())
        k = int(np.argmin((pxs - cxp) ** 2 + (pys - cyp) ** 2))
        ry, rx = int(pys[k]), int(pxs[k])
        sides = []
        if (pys < M).any():
            sides.append("N")
        if (pys >= H_img - M).any():
            sides.append("S")
        if (pxs < M).any():
            sides.append("W")
        if (pxs >= W_img - M).any():
            sides.append("E")
        aid = int(arc_map2[ry, rx])
        if aid < 1:
            for yy3, xx3 in zip(pys.tolist(), pxs.tolist()):
                if int(arc_map2[yy3, xx3]) >= 1:
                    aid = int(arc_map2[yy3, xx3])
                    break
        tr = skel_utils.trace_arc_ordered(
            skel2, deg2, (ry, rx), cap=config.CHANNEL_WALK_CAP_PX)
        _side = max(tr["sides"], key=lambda s: s["length"])
        tg = tangent_of(_side["path"])  # 图像坐标 (dx, dy向下)
        tg_d = [tg[0], -tg[1]]          # 整图方向（图纸 y 向上）
        # Y-2（2026-12-05 审查）：切线归一为一律朝块外——按代表点
        # 所在边（距边最近者）的外法线定符号，拼接配对方向判据
        # 不再受弧长侧别影响；切线与边平行（点乘=0）时保持原向。
        _outward = {"N": (0.0, 1.0), "S": (0.0, -1.0),
                    "W": (-1.0, 0.0), "E": (1.0, 0.0)}
        _edge_dist = {"N": ry, "S": H_img - 1 - ry,
                      "W": rx, "E": W_img - 1 - rx}
        _main_side = min(sides, key=lambda s: _edge_dist[s]) \
            if sides else None
        if _main_side:
            _nx, _ny = _outward[_main_side]
            if tg_d[0] * _nx + tg_d[1] * _ny < 0:
                tg_d = [-tg_d[0], -tg_d[1]]
        # Y-1（2026-12-05 审查）：长簇（贴边跑一段的线）不再只给
        # 质心单点，改记沿边起止范围；px/drawing 保留为簇参考
        # 点，拼接配对以 edge_run 起止为准。
        _long = len(pxs) > config.BOUNDARY_CLUSTER_RUN_MIN_PX
        _edge_run = None
        if _long and _main_side:
            if _main_side in ("W", "E"):
                _i0 = int(np.argmin(pys)); _i1 = int(np.argmax(pys))
            else:
                _i0 = int(np.argmin(pxs)); _i1 = int(np.argmax(pxs))
            _edge_run = {
                "side": _main_side,
                "start_px": [int(pxs[_i0]), int(pys[_i0])],
                "end_px": [int(pxs[_i1]), int(pys[_i1])],
                "start_drawing": px_to_drawing(
                    int(pxs[_i0]), int(pys[_i0])),
                "end_drawing": px_to_drawing(
                    int(pxs[_i1]), int(pys[_i1])),
            }
        crossings.append({
            "id": "%s-BX-%03d" % (tile_name, len(crossings) + 1),
            "sides": sides,
            "px": [rx, ry],
            "drawing": px_to_drawing(rx, ry),
            "cluster_kind": "edge_run" if _long else "point",
            "edge_run": _edge_run,
            "tangent_drawing": [round(tg_d[0], 3), round(tg_d[1], 3)],
            "arc_id_final_skeleton": aid if aid >= 1 else None,
            # G-1：实为从穿越点出发较长一侧的弧长，非整弧长
            "arc_side_len_px": int(_side["length"]),
            "cluster_px": int(len(pxs)),
        })

    # ④边界附近候选线段与节点（运行内唯一 ID：块号+序号）
    near_segments = []
    for aid in sorted(arcs2):
        pix = arcs2[aid]["pixels"]
        dmin = min(min(x, W_img - 1 - x, y, H_img - 1 - y)
                   for (y, x) in pix)
        if dmin > config.BOUNDARY_NEAR_PX:
            continue
        ea, eb = arcs2[aid]["end_a"], arcs2[aid]["end_b"]
        near_segments.append({
            "id": "%s-BSEG-%03d" % (tile_name, len(near_segments) + 1),
            "arc_id_final_skeleton": int(aid),
            "length_px": int(arcs2[aid]["length"]),
            "end_a_drawing": px_to_drawing(ea[1], ea[0]) if ea else None,
            "end_b_drawing": px_to_drawing(eb[1], eb[0]) if eb else None,
            "min_dist_to_border_px": int(dmin),
            "crossing_ids": [c["id"] for c in crossings
                             if c["arc_id_final_skeleton"] == aid],
        })
    near_nodes = []
    for nd in clip_nodes:
        dmin = min(nd["cx"], W_img - 1 - nd["cx"],
                   nd["cy"], H_img - 1 - nd["cy"])
        if dmin > config.BOUNDARY_NEAR_PX:
            continue
        near_nodes.append({
            "id": "%s-BNODE-%03d" % (tile_name, len(near_nodes) + 1),
            "node_id": nd["node_id"], "zone_id": nd["zone_id"],
            "drawing": [nd["x"], nd["y"]],
            "min_dist_to_border_px": int(dmin),
        })

    # ⑤重叠区内对象来源块清单（对象整图坐标落入哪些 manifest 块）
    # Y-3（2026-12-05 审查）：overlap_objects 只收 source_tiles
    # ≥2 的真重叠区对象（与 R53 原文对齐）；全部对象另记
    # grid_tiles_containing（对象落在哪些网格块，tileA/val 等
    # 非网格块的拼接定位靠它）。
    _all_objects = []
    for nd in clip_nodes:
        src = _tiles_containing(nd["x"], nd["y"])
        if src:
            _all_objects.append({
                "kind": "clip_eyelet_node", "ref_id": nd["node_id"],
                "drawing": [nd["x"], nd["y"]],
                "source_tiles": src})
    for c in crossings:
        src = _tiles_containing(c["drawing"][0], c["drawing"][1])
        if src:
            _all_objects.append({
                "kind": "boundary_crossing", "ref_id": c["id"],
                "drawing": c["drawing"], "source_tiles": src})
    for z in zones:
        bx, by, bw, bh = z["bbox_px"]
        zr_d = [round(x1 + bx / ppu, 1), round(y2 - (by + bh) / ppu, 1),
                round(x1 + (bx + bw) / ppu, 1), round(y2 - by / ppu, 1)]
        src = [t["tile_id"] for t in man_tiles
               if _rect_intersect(zr_d, t["bbox_drawing"])]
        if src:
            _all_objects.append({
                "kind": "clip_zone", "ref_id": z["zone_id"],
                "bbox_drawing": zr_d, "source_tiles": src})
    overlap_objects = [o for o in _all_objects
                       if len(o["source_tiles"]) >= 2]

    out["boundary_continuation"] = {
        "tile_bbox_drawing": [round(v, 1) for v in bbox],
        "tile_bbox_note": "渲染范围（含与相邻块的重叠带）",
        "overlap_bands": overlap_bands,
        "px_to_drawing_transform": {
            "origin_drawing": [round(x1, 1), round(y2, 1)],
            "px_per_unit": ppu,
            "image_size_px": [W_img, H_img],
            "formula": "drawing_x = x1 + px/ppu; "
                       "drawing_y = y2 - py/ppu（图像 y 向下，图纸 y 向上）",
            "inverse": "px = (drawing_x - x1)*ppu; "
                       "py = (y2 - drawing_y)*ppu",
        },
        "boundary_crossings": crossings,
        "boundary_near_segments": near_segments,
        "boundary_near_nodes": near_nodes,
        "overlap_objects": overlap_objects,
        "grid_tiles_containing": _all_objects,
        "params": {"BOUNDARY_MARGIN_PX": config.BOUNDARY_MARGIN_PX,
                   "BOUNDARY_NEAR_PX": config.BOUNDARY_NEAR_PX,
                   "BOUNDARY_CLUSTER_RUN_MIN_PX":
                       config.BOUNDARY_CLUSTER_RUN_MIN_PX},
        "note": "R53 五项记录；只记录不改识别结果。坐标 drawing 为"
                "整图坐标（图纸单位），px 为块内像素坐标。"
                "tangent_drawing 一律朝块外（按所在边外法线归一，"
                "2026-12-05 审查 Y-2）；cluster_kind=edge_run 时"
                "位置以 edge_run 沿边起止为准，px/drawing 为簇参考"
                "点（Y-1）；arc_side_len_px 为从穿越点出发较长一侧"
                "弧长，非整弧长（G-1）；overlap_objects 只收来源块"
                "≥2 的真重叠区对象，全部对象见 grid_tiles_containing"
                "（Y-3）。距边 3px 处断掉的近边断头不产生穿越候选，"
                "靠 boundary_near_segments（40px）兜底（G-2）。",
    }

    # manifest 衔接：本块条目回写接续数据摘要（tileA/val 不在
    # manifest 网格内，跳过并在报告注明）。G-3：回写是整文件
    # 读-改-写，只适合串行跑；将来并行跑多块须改每块独立
    # 摘要文件再汇总，避免互相覆盖。
    if tile_name in {t["tile_id"] for t in man_tiles}:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        for t in man["tiles"]:
            if t["tile_id"] == tile_name:
                # manifest 状态机（GPT R54 复审 P1-4）：分阶段状态
                # render/recognition/continuation/review 分开记，
                # status 为汇总态（rendered/recognized/partial/
                # failed/reviewed）；stats 回写本轮计数，不再 null。
                zstat = {}
                for zr in channels:
                    zstat[zr["status"]] = zstat.get(zr["status"], 0) + 1
                t["render_status"] = "rendered"
                t["recognition_status"] = "recognized"
                t["continuation_status"] = "recorded"
                t.setdefault("review_status", "not_reviewed")
                t["status"] = "recognized"
                t["stats"] = {
                    "run_id": out["run_id"],
                    "skeleton_px": counts2["skeleton_px"],
                    "foreground_px": counts2["foreground_px"],
                    "endpoints_deg1": counts2["endpoints_deg1"],
                    "junction_px_deg3": counts2["junction_px_deg3"],
                    "n_clip_zones": len(channels),
                    "n_eyelet_nodes": len(clip_nodes),
                    "zone_status_counts": zstat,
                    "source_json": "qa/%s/channel_fix_%s.json"
                    % (spec["work"], ts),
                }
                t["boundary_continuation"] = {
                    "run_id": out["run_id"],
                    "json": "qa/%s/channel_fix_%s.json" % (spec["work"], ts),
                    "skeleton_png": "qa/%s/%s" % (spec["work"],
                                                  skel_png.name),
                    "n_crossings": len(crossings),
                    "n_boundary_segments": len(near_segments),
                    "n_boundary_nodes": len(near_nodes),
                    "n_overlap_objects": len(overlap_objects),
                    "recorded_at": datetime.now().isoformat(
                        timespec="seconds"),
                }
        man_path.write_text(json.dumps(man, ensure_ascii=False,
                                       indent=1), encoding="utf-8")

    # ---- 叠加图（同一运行编号 ts）----
    # 1) 遮罩图：原图 + 区掩膜半透明 + 区号
    vis_m = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    tint = vis_m.copy()
    tint[zone_mask > 0] = (255, 200, 0)
    vis_m = cv2.addWeighted(vis_m, 0.55, tint, 0.45, 0)
    for z in zones:
        bx, by, bw, bh = z["bbox_px"]
        cv2.putText(vis_m, z["zone_id"], (bx, max(by - 8, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (200, 0, 0), 2)
    mask_png = config.QA_DIR / ("%s_channel_fix_mask_overlay_%s.png" % (tile_name, ts))
    cv2.imwrite(str(mask_png), vis_m)

    # 2) 通道图（展示图）：只展示主干（用户2026-12-03 21:19定）
    #    ——图上只画最终路径骨架（红线），不画补线前骨架（蓝）、
    #    节点圆圈、断口标记、待确认×、笔画桩圈等一切附加标记；
    #    连接/节点/待确认等关系只记 JSON（pairs_drawn/
    #    connection_pairs/entity_center/pending），数据侧不变。
    #    补线仍参与内部连通计算（fg2/skel2），图上与普通骨架
    #    同为红线。（此前口径：绿线2026-12-03去掉、品红断口圈
    #    19:37去掉、卡扣节点圆圈19:28加——本轮起展示图一律只
    #    画骨架；节点图/遮罩图仍为诊断图，不受此口径影响。）
    vis_c = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    vis_c[skel2 > 0] = (0, 0, 255)
    chan_png = config.QA_DIR / ("%s_channel_fix_channel_overlay_%s.png" % (tile_name, ts))
    cv2.imwrite(str(chan_png), vis_c)
    zx1, zy1, zx2, zy2 = ZOOM_CZ34_PX
    chan_zoom_png = config.QA_DIR / (
        "%s_channel_fix_channel_overlay_zoom_CZ34_%s.png" % (tile_name, ts))
    cv2.imwrite(str(chan_zoom_png), vis_c[zy1:zy2, zx1:zx2])

    # 3) 节点图：最终骨架红 + 节点候选蓝 + 穿越点品红
    vis_n = cv2.cvtColor(gg, cv2.COLOR_GRAY2BGR)
    vis_n[skel2 > 0] = (0, 0, 255)
    for nd in clip_nodes:
        cv2.circle(vis_n, (nd["cx"], nd["cy"]), int(nd["r_px"]),
                   (255, 0, 0), 3)
        cv2.drawMarker(vis_n, (nd["cx"], nd["cy"]), (255, 0, 0),
                       cv2.MARKER_CROSS, 24, 3)
        cv2.putText(vis_n, "%s %s" % (nd["node_id"], nd["zone_id"]),
                    (nd["cx"] + int(nd["r_px"]) + 6, nd["cy"] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 0), 2)
        for (px_, py_) in nd["path_crossing_points_px"]:
            cv2.circle(vis_n, (px_, py_), 10, (255, 0, 255), 3)
    node_png = config.QA_DIR / ("%s_channel_fix_node_overlay_%s.png" % (tile_name, ts))
    cv2.imwrite(str(node_png), vis_n)
    out["overlays"] = {"mask": mask_png.name, "channel": chan_png.name,
                       "channel_zoom_CZ34": chan_zoom_png.name,
                       "node": node_png.name}

    # 溯源收尾：输出清单哈希（JSON 本身不计自哈希）、结束时间、
    # 退出码（GPT 第三轮复核 §5）
    provenance["outputs"] = [
        {"path": str(p.relative_to(config.ROOT)),
         "sha256": _sha256_file(p)}
        for p in (mask_png, chan_png, chan_zoom_png, node_png, skel_png)]
    provenance["finished_at"] = datetime.now().isoformat(
        timespec="seconds")
    provenance["exit_code"] = 0

    out_path = config.WORK_DIR / ("channel_fix_%s.json" % ts)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1,
                                   default=str), encoding="utf-8")
    print("== %s 通道恢复整改 ts=%s ==" % (tile_name, ts))
    for zr in channels:
        print("%s 交点(断口桩)%d 路径桩%d 卡扣桩%d 穿界点%d | 接上%d对 "
              "待确认%d | %s | 窗口分量 %d->%d 端点 %d->%d" % (
                  zr["zone_id"], len(zr["inventory_cut_endpoints"]),
                  len(zr["path_stubs"]), len(zr["clip_stroke_stubs"]),
                  len(zr["inventory_entry_exit"]), len(zr["pairs_drawn"]),
                  len(zr["pending"]), zr["status"],
                  zr["window_before"]["components"],
                  zr["window_after"]["components"],
                  zr["window_before"]["endpoints"],
                  zr["window_after"]["endpoints"]))
    print("补线后计数:", counts2)
    print("对练习1差:", out["delta_vs_practice1"])
    print("叠加图:", out["overlays"])
    print("产物:", out_path)


if __name__ == "__main__":
    main()
