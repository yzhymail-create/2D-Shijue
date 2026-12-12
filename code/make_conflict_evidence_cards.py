# -*- coding: utf-8 -*-
"""GPT 第十三轮复审任务 B：冲突证据可视化（CG001–CG022，每组一张证据卡），
v2（2026-12-12，GPT 第十四轮补充核验 §2）：证据字段口径规范化
（missing_fields 只含必需缺失，与 ranking 同源；说明性缺失另列
informational_missing_fields）+ 新增③焦点放大图。

只读 stitch_result_65tiles.json + 各块 work JSON + 各块渲染图（qa/tiles），
不改生产代码、不改阈值、不跑 Kaggle、不推仓。产物：
  qa/stitch_pilot/conflict_evidence_cards_20261212/<CGxxx>_evidence.png
  qa/stitch_pilot/conflict_evidence_cards_20261212/<CGxxx>_evidence.json
  qa/stitch_pilot/conflict_evidence_cards_20261212/README.md
  qa/stitch_pilot/conflict_evidence_cards_20261212/manifest.json（另由
  code/make_evidence_manifest.py 生成）
v1 产物在 qa/stitch_pilot/conflict_evidence_cards_20261210/，原始证据不覆盖。
参数只在 code/config.py（CONFLICT_EVIDENCE_*）。

每张卡自上而下：标题/裁决行 → 各相关块局部裁剪并排（窗口=焦点外扩
CONTEXT_UNITS，叠加弧折线/BX/虚拟投影点/CE 箭头/ID 标注）→ 全窗口
示意图（块框、重叠区、全部候选弧、附着点、图例）→ 焦点放大图（③，
与示意图同一画法、更紧的窗口）→ 逐 CE 证据表（④）。
人工真值字段默认“未标注”，由人工在 JSON 里填。

运行：PYTHONPATH=.pylibs <py312>/python3.12 code/make_conflict_evidence_cards.py
（系统 python3.12 stdlib 缺 json，别用它；见任务要求）
样例：... make_conflict_evidence_cards.py CG006 CG010（只生成指定组，先做
样例修复、看图验收后再全量生成；全量生成不覆盖 v1 原始证据）。
"""
import hashlib
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_CODE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CODE_DIR.parent
sys.path.insert(0, str(_CODE_DIR))
import config  # noqa: E402

FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

CE_COLORS = ["#D62728", "#1F77B4", "#2CA02C", "#FF7F0E", "#9467BD", "#8C564B"]
GA_COLORS = ["#D62728", "#1F77B4", "#2CA02C", "#FF7F0E", "#9467BD",
             "#17BECF", "#E377C2", "#7F7F7F"]


def font(size, bold=False):
    for path in ((FONT_BOLD if bold else FONT_REG), FONT_FALLBACK):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wrap(draw, text, fnt, max_w):
    """按像素宽折行（中文按字切，ASCII 按词优先）。"""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = (cur + " " + word).strip() if cur else word
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    # 再按字切超长行
    out = []
    for line in lines:
        while draw.textlength(line, font=fnt) > max_w and len(line) > 1:
            cut = len(line) // 2
            while cut > 1 and draw.textlength(line[:cut], font=fnt) > max_w:
                cut -= 1
            out.append(line[:cut])
            line = line[cut:]
        out.append(line)
    return out


def decimate(pts, cap=500):
    if len(pts) <= cap:
        return [(float(x), float(y)) for x, y in pts]
    step = math.ceil(len(pts) / cap)
    out = [(float(x), float(y)) for x, y in pts[::step]]
    if out[-1] != (float(pts[-1][0]), float(pts[-1][1])):
        out.append((float(pts[-1][0]), float(pts[-1][1])))
    return out


def short_bx(full_id):
    """channel_fix_...:T_r04_c01:T_r04_c01-BX-001 -> T_r04_c01-BX-001"""
    return full_id.split(":")[-1] if full_id else None


def short_obs(full_id):
    """...:T_r04_c01:ARC001 -> T_r04_c01:ARC001"""
    parts = (full_id or "").split(":")
    return ":".join(parts[-2:]) if len(parts) >= 2 else full_id


TANGENT_FIELDS = ("bx_tangent_diff_deg", "arc_tangent_diff_deg")


def normalize_evidence_fields(ce, audit_entry, ranking_missing, rel_by_ce, cid):
    """逐 CE 证据字段的唯一规范化来源（GPT 第十四轮补充核验 §2，2026-12-12）。

    根因：旧 `merged_missing_fields` 把两类不同性质的缺失塞进同一个
    `missing_fields`，而 `evidence_completeness` 照抄 ranking（ranking
    只算切线缺失）——于是 45 条 through_arc CE 全出现
    `complete` + `missing_fields` 非空、ranking 缺失却为空的矛盾
    （CG006 CE055/CE058 只是被抽查到的两例，全量 22 组 49 条 CE
    中 45 条 through_arc 全部如此；4 条 coincident_bx 本来就无缺失）。

    分类口径（与补充核验建议一致）：
    - required（必需缺失）：决定完整度的缺失，目前只有两项切线差
      缺失。卡片不得新增必需项——必需缺失必须与 ranking 同源，
      否则生成时直接报错，不静默写出不一致的 JSON。
    - informational（说明性缺失）：不降低完整度，仅作说明——
      through_arc 的 bx_b 缺失（该 kind 对侧本来就没有独立 BX，
      只有虚拟投影点）、supporting 为空（无重复观测）、无曲线
      重叠关系。
    - 非 through_arc 的 CE 若 bx_b 缺失，是真缺失（该 kind 对侧
      BX 应存在），计入 required；当前数据 4 条 coincident_bx
      的 bx_b 均存在，此分支只作防御。
    - completeness 只由必需缺失决定（与
      `stitch_pilot._evidence_fields` 同规则）：必需缺失为空 complete、
      两项切线都缺 missing、其余 partial。绝不出现 complete +
      必需缺失非空的矛盾（这正是 CG006 问题的根因）。
    """
    e, a = ce or {}, audit_entry or {}
    ranking_missing = list(ranking_missing or [])
    for k in ranking_missing:
        if k not in TANGENT_FIELDS:
            raise ValueError(
                "%s: ranking 缺失字段 %r 不在切线字段内，卡片无法分类"
                % (cid, k))
    tangent_missing = [k for k in TANGENT_FIELDS if e.get(k) is None]
    required = sorted({("%s缺失" % k) for k in ranking_missing}
                      | {("%s缺失" % k) for k in tangent_missing})
    informational = []
    if e.get("bx_b") is None and a.get("bx_b") is None:
        kind = e.get("kind") or a.get("kind")
        if kind == "through_arc":
            informational.append(
                "bx_b缺失（through_arc：对侧无重合BX，只有虚拟投影点）")
        else:
            required = sorted(set(required) | {"bx_b缺失（对侧 BX 应存在）"})
    if not e.get("supporting") and not (a.get("supporting_sources")):
        informational.append("supporting为空（无其他BX对同物理接续的重复观测）")
    if cid not in (rel_by_ce or {}):
        informational.append("arc_overlap_relations中无本CE的曲线重叠关系")
    if len(tangent_missing) == 0:
        tangent_completeness = "complete"
    elif len(tangent_missing) == 2:
        tangent_completeness = "missing"
    else:
        tangent_completeness = "partial"
    # 完整度只由必需缺失决定（与 stitch_pilot._evidence_fields 同规则，
    # 当前数据必需缺失只有切线两项，故与 ranking 的 complete/partial/
    # missing 逐字一致）：必需缺失为空 complete；两项切线都缺 missing；
    # 其余（缺一项切线、或防御分支的非切线必需缺失）partial。绝不出现
    # complete + 必需缺失非空的矛盾（这正是 CG006 问题的根因）。
    if not required:
        completeness = "complete"
    elif tangent_completeness == "missing":
        completeness = "missing"
    else:
        completeness = "partial"
    return {"required": required,
            "informational": sorted(set(informational)),
            "completeness": completeness}


def assert_evidence_consistency(cid, normalized, ranking_entry):
    """详情与 ranking 的证据字段一致性断言（生成时 fail-closed）：
    必需缺失与 ranking 的 missing_fields 逐字对应、完整度一致。
    任一不符即抛错，不写出不一致的 JSON。"""
    r = ranking_entry or {}
    want_missing = sorted({("%s缺失" % k) for k in (r.get("missing_fields") or [])})
    if sorted(normalized["required"]) != want_missing:
        raise ValueError(
            "%s: 必需缺失与 ranking 不一致：详情 %s vs ranking %s"
            % (cid, normalized["required"], want_missing))
    if normalized["completeness"] != r.get("evidence_completeness"):
        raise ValueError(
            "%s: 完整度与 ranking 不一致：详情 %s vs ranking %s"
            % (cid, normalized["completeness"],
               r.get("evidence_completeness")))


class _LabelPlacer:
    """同面板多标签防堆叠放置（冷读 B-🟡2，2026-12-10）。

    旧实现只轮换 8 档固定偏移（最大 ±58px）：同一物理点上 3 条 CE +
    2 个 BX + 2 个虚拟投影点时，7 个标签挤在同一点，全叠成一团。
    新实现：按环递增半径 × 8 方向逐档试放，取第一个与已放标签矩形
    不重叠（留 6px 间隙）且夹在画布内的位置；标签与锚点之间画引线
    （_label 里画），保证焦点处每个标签都可读。"""

    _RADII = (36, 62, 90, 120, 155, 195, 240, 290, 350, 420, 500)
    _ANGLES = tuple(math.pi * k / 4 for k in range(8))

    def __init__(self, panel_w, panel_h):
        self.w, self.h = panel_w, panel_h
        self.placed = []  # [(x1, y1, x2, y2)] 已放标签矩形
        self.pending = []  # [(anchor, (x, y, w, h), text, color, font)]
        self.last_box = None
        self.last_anchor = None

    def place(self, xy, tw, th):
        px, py = xy
        pad = 6
        for r in self._RADII:
            for a in self._ANGLES:
                ox = int(round(r * math.cos(a)))
                oy = int(round(r * math.sin(a)))
                x = px + ox - tw // 2
                y = py + oy - th // 2
                x = max(2, min(x, self.w - tw - 4))
                y = max(2, min(y, self.h - th - 4))
                box = (x - pad, y - pad, x + tw + pad, y + th + pad)
                if any(not (box[2] < o[0] or box[0] > o[2]
                            or box[3] < o[1] or box[1] > o[3])
                       for o in self.placed):
                    continue
                self.placed.append(box)
                self.last_box = (x, y, tw, th)
                self.last_anchor = (px, py)
                return x, y
        # 实在放不下：退回旧式轮换偏移（保底，不丢标签）
        x = max(2, min(px + 14, self.w - tw - 4))
        y = max(2, min(py - 30, self.h - th - 4))
        self.placed.append((x - pad, y - pad, x + tw + pad, y + th + pad))
        self.last_box = (x, y, tw, th)
        self.last_anchor = (px, py)
        return x, y

    def flush(self, draw):
        """两阶段绘制：先画全部引线、再画全部标签框+文字，避免后画
        的引线横穿先画的标签文字（B-🟡2 复核发现）。"""
        for anchor, box, _text, color, _fnt in self.pending:
            ax, ay = anchor
            bx, by, bw, bh = box
            cx = max(bx, min(ax, bx + bw))
            cy = max(by, min(ay, by + bh))
            if (cx, cy) != (ax, ay):
                draw.line([(ax, ay), (cx, cy)], fill=color, width=2)
        pad = 3
        for _anchor, box, text, color, fnt in self.pending:
            x, y, w, h = box
            draw.rectangle([x - pad, y - pad, x + w + pad, y + h + pad],
                           fill="white", outline=color, width=1)
            draw.text((x, y), text, fill=color, font=fnt)
        self.pending = []


class CardBuilder:
    def __init__(self, stitch, tile_bbox, tile_work, bx_map, ga_map, ce_map,
                 rel_by_ce):
        self.stitch = stitch
        self.tile_bbox = tile_bbox      # tile -> [x1,y1,x2,y2]
        self.tile_work = tile_work      # tile -> work json (boundary_crossings...)
        self.bx = bx_map                # full bx id -> {drawing, tangent, sides, tile}
        self.ga = ga_map                # GA id -> points_drawing
        self.ce = ce_map
        self.rel_by_ce = rel_by_ce

    # ---------- geometry helpers ----------
    def focus_points(self, group):
        pts = []
        for a in group.get("audit", []):
            for key in ("attachment_a_global", "attachment_b_global"):
                p = (a.get(key) or {}).get("point_drawing")
                if p:
                    pts.append((float(p[0]), float(p[1])))
            if a.get("bx_b_virtual_point"):
                p = a["bx_b_virtual_point"]
                pts.append((float(p[0]), float(p[1])))
        for bx_id in group.get("bx_ids", []):
            b = self.bx.get(bx_id)
            if b:
                pts.append((float(b["drawing"][0]), float(b["drawing"][1])))
        return pts

    def window(self, group):
        pts = self.focus_points(group)
        ctx = config.CONFLICT_EVIDENCE_CONTEXT_UNITS
        x1 = min(p[0] for p in pts) - ctx
        x2 = max(p[0] for p in pts) + ctx
        y1 = min(p[1] for p in pts) - ctx
        y2 = max(p[1] for p in pts) + ctx
        return (x1, y1, x2, y2), pts

    def involved_tiles(self, group):
        tiles = []
        for pair in group.get("tile_pairs", []):
            for t in pair:
                if t not in tiles:
                    tiles.append(t)
        for a in group.get("audit", []):
            for obs in a.get("local_arc_observation_ids", []):
                t = short_obs(obs).split(":")[0]
                if t not in tiles:
                    tiles.append(t)
        return sorted(tiles)

    def involved_gas(self, group):
        gas = []
        att = group.get("attachment", {})
        if att.get("global_arc_id"):
            gas.append(att["global_arc_id"])
        for cid in group.get("continuation_ids", []):
            e = self.ce.get(cid)
            if e:
                for k in ("global_arc_a", "global_arc_b"):
                    if e.get(k) and e[k] not in gas:
                        gas.append(e[k])
        return gas

    # ---------- drawing primitives (panel coords: drawing->panel) ----------
    def _mk_xform(self, win, px0, py0, scale):
        x1, y1, _x2, y2 = win
        def f(p):
            return (px0 + (p[0] - x1) * scale, py0 + (y2 - p[1]) * scale)
        return f

    def _label(self, draw, xy, text, fnt, color="black", anchor="lt",
               placer=None):
        # 白底黑边标签；placer 给出时按防堆叠规则选位（见 _LabelPlacer），
        # 只登记待绘制，由 placer.flush() 两阶段画（先全部引线、再
        # 全部框+文字，避免引线横穿文字）；无 placer 时立即画。
        bbox = draw.textbbox((0, 0), text, font=fnt)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if placer is not None:
            x, y = placer.place(xy, w, h)
            placer.pending.append((xy, (x, y, w, h), text, color, fnt))
            return
        x, y = xy
        if anchor == "rt":
            x -= w
        elif anchor == "ct":
            x -= w // 2
        pad = 3
        draw.rectangle([x - pad, y - pad, x + w + pad, y + h + pad],
                       fill="white", outline=color, width=1)
        draw.text((x, y), text, fill=color, font=fnt)


    def _diamond(self, draw, xy, r, color):
        x, y = xy
        draw.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)],
                     outline=color, width=3)
        draw.ellipse([x - 2, y - 2, x + 2, y + 2], fill=color)

    def _draw_arcs(self, draw, xform, gas, width=3):
        for i, gid in enumerate(gas):
            pts = self.ga.get(gid)
            if not pts:
                continue
            col = GA_COLORS[i % len(GA_COLORS)]
            xy = [xform(p) for p in decimate(pts)]
            if len(xy) >= 2:
                draw.line(xy, fill=col, width=width, joint="curve")
            for end in (xy[0], xy[-1]):
                draw.ellipse([end[0] - 5, end[1] - 5, end[0] + 5, end[1] + 5],
                             outline=col, width=2)

    def _draw_markers(self, draw, xform, group, fnt_small, label=True,
                      panel_w=2400, panel_h=1600, placer=None):
        """BX 菱形、虚拟投影点、附着点、CE 箭头。返回标注清单供图例核对。
        placer 由调用方传入时共用（示意图里 GA 标签与 BX/CE/VP 标签
        必须进同一个防堆叠器，否则两拨标签互相遮挡——v2 样例复核发现）；
        不传时自建（裁剪图只用这一拨标签）。自建的才在此 flush，
        共用的由调用方统一 flush。"""
        own_placer = placer is None
        if own_placer:
            placer = _LabelPlacer(panel_w, panel_h)
        marks = []
        for bx_id in group.get("bx_ids", []):
            b = self.bx.get(bx_id)
            if not b:
                marks.append({"kind": "bx_missing", "bx_id": bx_id})
                continue
            xy = xform(b["drawing"])
            self._diamond(draw, xy, 10, "#FF7F0E")
            if label:
                self._label(draw, xy, short_bx(bx_id), fnt_small,
                            color="#B25A00", placer=placer)
            marks.append({"kind": "bx", "bx_id": bx_id,
                          "point_drawing": [float(v) for v in b["drawing"]]})
        for a in group.get("audit", []):
            vp = a.get("bx_b_virtual_point")
            if vp:
                xy = xform((float(vp[0]), float(vp[1])))
                draw.line([xy[0] - 9, xy[1] - 9, xy[0] + 9, xy[1] + 9],
                          fill="#9467BD", width=3)
                draw.line([xy[0] - 9, xy[1] + 9, xy[0] + 9, xy[1] - 9],
                          fill="#9467BD", width=3)
                if label:
                    self._label(draw, xy, "VP:" + a["continuation_id"],
                                fnt_small, color="#9467BD", placer=placer)
        # 附着点（绿圈）+ CE 箭头
        for i, cid in enumerate(group.get("continuation_ids", [])):
            col = CE_COLORS[i % len(CE_COLORS)]
            e = self.ce.get(cid)
            if not e:
                continue
            pa = (e.get("attachment_a_global") or {}).get("point_drawing")
            pb = (e.get("attachment_b_global") or {}).get("point_drawing")
            if pa:
                xy = xform((float(pa[0]), float(pa[1])))
                draw.ellipse([xy[0] - 8, xy[1] - 8, xy[0] + 8, xy[1] + 8],
                             outline="#2CA02C", width=3)
            if pa and pb:
                a_xy = xform((float(pa[0]), float(pa[1])))
                b_xy = xform((float(pb[0]), float(pb[1])))
                dx, dy = b_xy[0] - a_xy[0], b_xy[1] - a_xy[1]
                dist = math.hypot(dx, dy)
                if dist < 6:
                    # 两端重合：沿 BX 切线画一段方向短箭（否则箭头看不见）
                    tang = None
                    bx_id = e.get("bx_a")
                    if bx_id and self.bx.get(bx_id):
                        tang = self.bx[bx_id].get("tangent")
                    ux, uy = (0.0, -1.0)
                    if tang:
                        # drawing 切线 (dx,dy) -> 面板 (dx,-dy)
                        n = math.hypot(tang[0], tang[1]) or 1.0
                        ux, uy = tang[0] / n, -tang[1] / n
                    tip = (a_xy[0] + ux * 46, a_xy[1] + uy * 46)
                    draw.line([a_xy, tip], fill=col, width=3)
                    self._arrowhead(draw, a_xy, tip, col)
                    if label:
                        self._label(draw, tip, cid, fnt_small, color=col,
                                    placer=placer)
                else:
                    draw.line([a_xy, b_xy], fill=col, width=3)
                    self._arrowhead(draw, a_xy, b_xy, col)
                    if label:
                        mx, my = (a_xy[0] + b_xy[0]) / 2, (a_xy[1] + b_xy[1]) / 2
                        self._label(draw, (mx, my), cid, fnt_small,
                                    color=col, placer=placer)
        if own_placer:
            placer.flush(draw)
        return marks

    @staticmethod
    def _arrowhead(draw, tail, tip, col):
        dx, dy = tip[0] - tail[0], tip[1] - tail[1]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        px, py = -uy, ux
        p1 = (tip[0] - ux * 14 + px * 7, tip[1] - uy * 14 + py * 7)
        p2 = (tip[0] - ux * 14 - px * 7, tip[1] - uy * 14 - py * 7)
        draw.polygon([tip, p1, p2], fill=col)

    # ---------- panels ----------
    def crop_panel(self, tile, win, gas, group, panel_w):
        """单块局部裁剪（窗口∩块框），叠加标注；返回 PIL 图、裁剪框与
        实测显示倍率（panel_w / 裁剪原宽，随窗口大小而变）。"""
        x1, y1, x2, y2 = win
        tb = self.tile_bbox[tile]
        cx1, cy1 = max(x1, tb[0]), max(y1, tb[1])
        cx2, cy2 = min(x2, tb[2]), min(y2, tb[3])
        img_path = (_PROJECT_ROOT / "qa" / "tiles" / tile /
                    ("%s_full_8px.png" % tile))
        img = Image.open(img_path).convert("RGB")
        ppu = 8.0
        # 渲染图坐标：px=(x-tb_x1)*ppu, py=(tb_y2-y)*ppu
        left = int(round((cx1 - tb[0]) * ppu))
        upper = int(round((tb[3] - cy2) * ppu))
        right = int(round((cx2 - tb[0]) * ppu))
        lower = int(round((tb[3] - cy1) * ppu))
        crop = img.crop((left, upper, right, lower))
        scale_disp = panel_w / crop.width
        disp_h = max(1, int(round(crop.height * scale_disp)))
        crop = crop.resize((panel_w, disp_h), Image.LANCZOS)
        draw = ImageDraw.Draw(crop)
        # 窗口内图纸坐标 -> 裁剪图坐标
        def xf(p):
            return ((p[0] - cx1) * ppu * scale_disp,
                    (cy2 - p[1]) * ppu * scale_disp)
        # 块框（蓝）与重叠区（橙虚线框）
        draw.rectangle([xf((tb[0], tb[3]))[0], xf((tb[0], tb[3]))[1],
                        xf((tb[2], tb[1]))[0], xf((tb[2], tb[1]))[1]],
                       outline="#1F77B4", width=3)
        work = self.tile_work.get(tile, {})
        bc = (work.get("boundary_continuation") or {})
        for band in bc.get("overlap_bands", []):
            nb = band.get("tile_id")
            if nb not in self.involved_tiles(group):
                continue
            r = band["overlap_rect_drawing"]
            rx1, ry1, rx2, ry2 = max(r[0], cx1), max(r[1], cy1), \
                min(r[2], cx2), min(r[3], cy2)
            if rx2 <= rx1 or ry2 <= ry1:
                continue
            a, b = xf((rx1, ry2)), xf((rx2, ry1))
            for off in range(0, int(b[0] - a[0]) + 1, 16):
                draw.line([a[0] + off, a[1], min(a[0] + off + 8, b[0]), a[1]],
                          fill="#FF7F0E", width=3)
                draw.line([a[0] + off, b[1], min(a[0] + off + 8, b[0]), b[1]],
                          fill="#FF7F0E", width=3)
            draw.line([a, (a[0], b[1])], fill="#FF7F0E", width=2)
            draw.line([(b[0], a[1]), b], fill="#FF7F0E", width=2)
        self._draw_arcs(draw, xf, gas, width=4)
        f_small = font(24)
        self._draw_markers(draw, xf, group, f_small,
                           panel_w=panel_w, panel_h=disp_h)
        # 比例尺：10 图纸单位
        bar = 10 * ppu * scale_disp
        yb = disp_h - 18
        draw.line([(14, yb), (14 + bar, yb)], fill="black", width=4)
        draw.text((14, yb - 26), "10 units", fill="black", font=font(22))
        return crop, (cx1, cy1, cx2, cy2), scale_disp

    def schematic_panel(self, win, gas, group, panel_w):
        x1, y1, x2, y2 = win
        panel_h = int(round(panel_w * (y2 - y1) / (x2 - x1)))
        img = Image.new("RGB", (panel_w, panel_h), "white")
        draw = ImageDraw.Draw(img)
        scale = panel_w / (x2 - x1)
        xf = self._mk_xform(win, 0, 0, scale)
        f_small, f_mid = font(24), font(26)
        # 网格每 20 单位
        gx = math.ceil(x1 / 20.0) * 20
        while gx <= x2:
            a, b = xf((gx, y2)), xf((gx, y1))
            draw.line([a, b], fill="#EEEEEE", width=1)
            draw.text((a[0] + 2, 4), str(int(gx)), fill="#999999", font=font(20))
            gx += 20
        gy = math.ceil(y1 / 20.0) * 20
        while gy <= y2:
            a, b = xf((x1, gy)), xf((x2, gy))
            draw.line([a, b], fill="#EEEEEE", width=1)
            draw.text((4, a[1] + 2), str(int(gy)), fill="#999999", font=font(20))
            gy += 20
        # 重叠区（淡黄）与块框（蓝虚线）
        tiles = self.involved_tiles(group)
        for tile in tiles:
            tb = self.tile_bbox[tile]
            a, b = xf((tb[0], tb[3])), xf((tb[2], tb[1]))
            draw.rectangle([a, b], outline="#1F77B4", width=3)
            self._label(draw, (a[0] + 6, a[1] + 6), tile, f_mid, color="#1F77B4")
        for tile in tiles:
            bc = (self.tile_work.get(tile, {}).get("boundary_continuation") or {})
            for band in bc.get("overlap_bands", []):
                if band.get("tile_id") not in tiles:
                    continue
                r = band["overlap_rect_drawing"]
                a, b = xf((r[0], r[3])), xf((r[2], r[1]))
                draw.rectangle([a, b], fill="#FFF7CC", outline="#FF7F0E", width=2)
        self._draw_arcs(draw, xf, gas, width=5)
        # GA 标注与 BX/CE/VP 标注共用同一个 placer（v2 样例复核：两拨
        # 标签各用一个 placer 时，GA570/GA577 会压在 BX/CE 标签上）。
        # flush 只在最后统一做一次（先全部引线、再全部框+文字）。
        placer = _LabelPlacer(panel_w, panel_h)
        for i, gid in enumerate(gas):
            pts = self.ga.get(gid)
            if not pts:
                continue
            inside = [p for p in decimate(pts)
                      if x1 <= p[0] <= x2 and y1 <= p[1] <= y2]
            if inside:
                mid = inside[len(inside) // 2]
                xy = xf(mid)
                self._label(draw, xy, gid, f_mid,
                            color=GA_COLORS[i % len(GA_COLORS)],
                            placer=placer)
        self._draw_markers(draw, xf, group, f_small,
                           panel_w=panel_w, panel_h=panel_h, placer=placer)
        placer.flush(draw)
        # 图例
        legend = ["图例： 彩色折线=全局弧（见标注）  ◆橙=BX  ✕紫=虚拟投影点",
                  "○绿=附着点  彩色箭头=CE方向（颜色与CE一一对应）  蓝框=块框  黄区=块重叠区"]
        y = panel_h - 2 * 30 - 8
        draw.rectangle([8, y - 6, panel_w - 8, panel_h - 8],
                       fill="white", outline="black", width=1)
        for line in legend:
            draw.text((16, y), line, fill="black", font=f_small)
            y += 30
        return img

    def focus_window(self, group):
        """焦点窗口（GPT 第十四轮 §2.2/§2.1，2026-12-12）：全部焦点
        点包围盒外扩 FOCUS_MARGIN；边长不足 MIN_SPAN 时补到该值，
        避免单点焦点窗口过窄、标签无处可放。"""
        pts = self.focus_points(group)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        m = config.CONFLICT_EVIDENCE_FOCUS_MARGIN_UNITS
        x1, x2 = min(xs) - m, max(xs) + m
        y1, y2 = min(ys) - m, max(ys) + m
        span = config.CONFLICT_EVIDENCE_FOCUS_MIN_SPAN_UNITS
        if x2 - x1 < span:
            cx = (x1 + x2) / 2
            x1, x2 = cx - span / 2, cx + span / 2
        if y2 - y1 < span:
            cy = (y1 + y2) / 2
            y1, y2 = cy - span / 2, cy + span / 2
        return (x1, y1, x2, y2)

    def focus_panel(self, group, win, panel_w_max):
        """焦点放大图：与示意图同一画法，只换更紧的窗口；高度封顶
        FOCUS_MAX_HEIGHT_PX（过高时按比例缩小，实测放大倍率写进
        标题行，不谎报 2x）。返回（图，相对示意图的放大倍率）。"""
        fwin = self.focus_window(group)
        x1, y1, x2, y2 = fwin
        schem_scale = panel_w_max / (win[2] - win[0])
        scale = min(panel_w_max / (x2 - x1),
                    config.CONFLICT_EVIDENCE_FOCUS_MAX_HEIGHT_PX / (y2 - y1))
        panel_w = max(1, int(round((x2 - x1) * scale)))
        img = self.schematic_panel(fwin, self.involved_gas(group),
                                   group, panel_w)
        return img, round(scale / schem_scale, 2)

    def _window_note(self):
        """窗口说明（B-🟢1，2026-12-10）：旧文案“裁剪图再按 2x 放大
        显示”失实——CONFLICT_EVIDENCE_UPSCALE 从未参与缩放，实际
        倍率是 panel_w / 裁剪原宽（CG001 实测约 1.18x，随窗口大小
        而变）。现写实测倍率；build_card 未跑过时退回通用口径。"""
        base = ("窗口=全部附着点/BX点/虚拟投影点的包围盒外扩 %.0f 图纸单位"
                "（8px/单位下=%.0fpx/侧，高于GPT要求的边界两侧各40–80px）"
                % (config.CONFLICT_EVIDENCE_CONTEXT_UNITS,
                   config.CONFLICT_EVIDENCE_CONTEXT_UNITS * 8))
        scales = sorted(getattr(self, "last_display_scales", {}).values())
        if scales:
            if len(scales) == 1 or scales[0] == scales[-1]:
                return base + "；裁剪图按面板宽度等比显示（本卡实测 %.2fx）" % scales[0]
            return base + "；裁剪图按面板宽度等比显示（本卡实测 %.2f–%.2fx）" % (
                scales[0], scales[-1])
        return base + "；裁剪图按面板宽度等比显示（显示倍率随窗口大小而变，非固定值）"

    # ---------- JSON ----------
    def build_json(self, group, win, focus_pts, img_name, marks):
        gid = group["conflict_group_id"]
        ranking = {r["continuation_id"]: r
                   for r in group.get("evidence_ranking", [])}
        audit = {a["continuation_id"]: a for a in group.get("audit", [])}
        ces_json = []
        for cid in group.get("continuation_ids", []):
            e = self.ce.get(cid, {})
            a = audit.get(cid, {})
            r = ranking.get(cid, {})
            missing = normalize_evidence_fields(
                e, a, r.get("missing_fields"), self.rel_by_ce, cid)
            assert_evidence_consistency(cid, missing, r)
            # 重复观测关系：共享局部弧观测 / 共享 BX / 共享附着点
            dup = []
            for other_id, oe in self.ce.items():
                if other_id == cid:
                    continue
                shared_obs = set(e.get("arc_a", "") and [e.get("arc_a"), e.get("arc_b")]) & \
                    set([oe.get("arc_a"), oe.get("arc_b")])
                shared_obs.discard("")
                shared_bx = set([e.get("bx_a"), e.get("bx_b")]) & \
                    set([oe.get("bx_a"), oe.get("bx_b")])
                shared_bx.discard(None)
                if shared_obs or shared_bx:
                    dup.append({"continuation_id": other_id,
                                "shared_local_arc_observations": sorted(shared_obs),
                                "shared_bx_ids": sorted(shared_bx),
                                "same_conflict_group": other_id in group.get("continuation_ids", [])})
            overlap = e.get("overlap") or {}
            rels = self.rel_by_ce.get(cid, [])
            ces_json.append({
                "continuation_id": cid,
                "kind": e.get("kind"),
                "status": e.get("status"),
                "status_reason": e.get("status_reason"),
                "tile_pair": a.get("tile_pair") or [e.get("tile_a"), e.get("tile_b")],
                "bx_a": a.get("bx_a") or e.get("bx_a"),
                "bx_b": a.get("bx_b") or e.get("bx_b"),
                "bx_b_virtual_point": a.get("bx_b_virtual_point") or e.get("bx_b_virtual_point"),
                "local_arc_observation_ids": a.get("local_arc_observation_ids") or
                    [e.get("arc_a"), e.get("arc_b")],
                "global_arc_a": e.get("global_arc_a"),
                "global_arc_b": e.get("global_arc_b"),
                "claim_sides": a.get("claim_sides"),
                "claim_local_sources": a.get("claim_local_sources"),
                "attachment_a_global": a.get("attachment_a_global") or e.get("attachment_a_global"),
                "attachment_b_global": a.get("attachment_b_global") or e.get("attachment_b_global"),
                "dist_units": e.get("dist_units"),
                "bx_tangent_diff_deg": e.get("bx_tangent_diff_deg"),
                "arc_tangent_diff_deg": e.get("arc_tangent_diff_deg"),
                "endpoint_a_to_bx_dist_units": e.get("endpoint_a_to_bx_dist_units"),
                "endpoint_b_to_bx_dist_units": e.get("endpoint_b_to_bx_dist_units"),
                "curve_overlap": {
                    "overlap_length_px_on_a": overlap.get("overlap_length_px_on_a"),
                    "overlap_length_px_on_b": overlap.get("overlap_length_px_on_b"),
                    "intervals_on_a_px": overlap.get("intervals_on_a_px"),
                    "intervals_on_b_px": overlap.get("intervals_on_b_px"),
                    "ambiguous_on_a": overlap.get("ambiguous_on_a"),
                    "ambiguous_on_b": overlap.get("ambiguous_on_b"),
                    "ambiguity_on_a": overlap.get("ambiguity_on_a"),
                    "ambiguity_on_b": overlap.get("ambiguity_on_b"),
                    "overlap_relations": [{
                        "relation_id": rel.get("relation_id"),
                        "relation": rel.get("relation"),
                        "cover_frac_on_a": rel.get("cover_frac_on_a"),
                        "cover_frac_on_b": rel.get("cover_frac_on_b"),
                        "overlap_length_px": (rel.get("lengths_px") or {}).get("overlap_length_px"),
                        "geometric_union_length_px": (rel.get("lengths_px") or {}).get("geometric_union_length_px"),
                        "direction_correspondence": rel.get("direction_correspondence"),
                        "overlap_ambiguous": rel.get("overlap_ambiguous"),
                    } for rel in rels],
                },
                "evidence_completeness": missing["completeness"],
                "missing_fields": missing["required"],
                "informational_missing_fields": missing["informational"],
                "supporting_sources": a.get("supporting_sources") or e.get("supporting") or [],
                "duplicate_observation_relations": dup,
                "fail_reasons": e.get("fail_reasons"),
            })
        bx_json = []
        for bx_id in group.get("bx_ids", []):
            b = self.bx.get(bx_id)
            bx_json.append({"bx_id": bx_id,
                            "short_id": short_bx(bx_id),
                            "point_drawing": [float(v) for v in b["drawing"]] if b else None,
                            "tangent_drawing": b.get("tangent") if b else None,
                            "sides": b.get("sides") if b else None,
                            "tile": b.get("tile") if b else None,
                            "found_in_tile_work_json": bool(b)})
        tiles_json = []
        for t in self.involved_tiles(group):
            bands = []
            bc = (self.tile_work.get(t, {}).get("boundary_continuation") or {})
            for band in bc.get("overlap_bands", []):
                if band.get("tile_id") in self.involved_tiles(group):
                    bands.append(band)
            tiles_json.append({"tile": t,
                               "bbox_drawing": self.tile_bbox.get(t),
                               "render_png": "qa/tiles/%s/%s_full_8px.png" % (t, t),
                               "overlap_bands_with_involved_tiles": bands})
        return {
            "conflict_group_id": gid,
            "card_version": "v2-20261212",
            "source": {
                "stitch_result": config.CONFLICT_EVIDENCE_SOURCE_JSON,
                "stitch_result_sha256": sha256(_PROJECT_ROOT / config.CONFLICT_EVIDENCE_SOURCE_JSON),
                "generator": "code/make_conflict_evidence_cards.py",
                "gpt_review": "docs/GPT第十三轮独立复审反馈_main_fad212fa_20261209.md §2 P1 任务B",
            },
            "evidence_image": img_name,
            "attachment": group.get("attachment"),
            "decision": group.get("decision"),
            "reason": group.get("reason"),
            "ranking_basis": group.get("ranking_basis"),
            "threshold_version": group.get("threshold_version"),
            "window_drawing": [round(v, 3) for v in win],
            "window_context_units_each_side": config.CONFLICT_EVIDENCE_CONTEXT_UNITS,
            "window_note": self._window_note(),
            "focus_points_drawing": [[round(x, 3), round(y, 3)] for x, y in focus_pts],
            "tiles": tiles_json,
            "bx_list": bx_json,
            "global_arcs_involved": [{
                "global_arc_id": g,
                "n_points_drawing": len(self.ga.get(g, [])),
                "source_observations": next(
                    (a.get("source_observations") for a in self.stitch["global_arcs"]
                     if a["global_arc_id"] == g), []),
            } for g in self.involved_gas(group)],
            "continuation_edges": ces_json,
            "evidence_ranking": group.get("evidence_ranking"),
            "marker_check": marks,
            "manual_truth": {
                "verdict": "未标注",
                "options": list(config.CONFLICT_EVIDENCE_TRUTH_OPTIONS),
                "annotator": None,
                "annotated_at": None,
                "confidence": None,
                "note": "",
            },
            "notes": [
                "本卡只呈现证据，不自动选胜者；probable/candidate 状态以 stitch_result 为准。",
                "missing_fields 只含必需缺失（与 evidence_ranking 同源，"
                "生成时已断言一致）；说明性缺失见 informational_missing_fields，"
                "不降低 evidence_completeness（v2 口径，2026-12-12）。",
                "CE 两端重合（dist≈0）时，图中箭头沿 BX 切线方向画一段短箭表示 CE 方向，"
                "不代表真实几何位移。",
                "重叠区（黄区/橙框）取各块 work JSON boundary_continuation.overlap_bands。",
            ],
        }

    # ---------- whole card ----------
    def build_card(self, group):
        gid = group["conflict_group_id"]
        win, focus_pts = self.window(group)
        gas = self.involved_gas(group)
        tiles = self.involved_tiles(group)
        W = config.CONFLICT_EVIDENCE_CARD_WIDTH_PX
        M = 40
        f_title, f_head, f_body, f_small = font(46, bold=True), font(32, bold=True), font(28), font(24)
        # --- header (measure first on scratch) ---
        scratch = Image.new("RGB", (10, 10))
        sd = ImageDraw.Draw(scratch)
        att = group.get("attachment", {})
        uniq_focus = []
        for p in focus_pts:
            key = (round(p[0], 3), round(p[1], 3))
            if key not in uniq_focus:
                uniq_focus.append(key)
        focus_txt = "焦点 " + "; ".join("(%.3f, %.3f)" % p for p in uniq_focus)
        header_lines = [
            "%s  全局弧 %s  附着 %s %s" % (gid, att.get("global_arc_id"),
                                         att.get("attach_kind"), att.get("end")),
            "块对 " + "；".join("%s↔%s" % tuple(p) for p in group.get("tile_pairs", [])),
            "候选 " + "、".join(group.get("continuation_ids", [])) +
            "   |   BX " + "、".join(short_bx(b) or "?" for b in group.get("bx_ids", [])),
            "裁决 " + str(group.get("decision")),
            "理由 " + str(group.get("reason")),
            focus_txt,
            "窗口图纸坐标 [%.1f, %.1f, %.1f, %.1f]（焦点外扩 %.0f 单位/侧）" % (
                win[0], win[1], win[2], win[3], config.CONFLICT_EVIDENCE_CONTEXT_UNITS),
        ]
        wrapped = []
        for line in header_lines:
            wrapped.extend(wrap(sd, line, f_body, W - 2 * M))
        header_h = 70 + len(wrapped) * 40
        # --- crop panels ---
        cols = 2 if len(tiles) > 1 else 1
        panel_w = (W - 2 * M - (cols - 1) * 20) // cols
        crops, crop_boxes = [], []
        self.last_display_scales = {}
        for t in tiles:
            crop, cbox, scale_disp = self.crop_panel(t, win, gas, group, panel_w)
            crops.append((t, crop))
            crop_boxes.append(cbox)
            self.last_display_scales[t] = round(scale_disp, 2)
        crop_h = max(c.height for _, c in crops)
        cap_h = 44
        grid_rows = (len(crops) + cols - 1) // cols
        crops_h = grid_rows * (cap_h + crop_h) + (grid_rows - 1) * 20
        # --- schematic ---
        schem = self.schematic_panel(win, gas, group, W - 2 * M)
        # --- focus zoom (GPT 第十四轮 §2.2/§2.1：焦点标签堆叠、示意图留白）---
        focus_img, focus_zoom = self.focus_panel(group, win, W - 2 * M)
        focus_x = M + (W - 2 * M - focus_img.width) // 2
        # --- evidence table ---
        table_lines = ["逐 CE 证据（状态以 stitch_result 为准，本卡不选胜者）"]
        ranking = {r["continuation_id"]: r
                   for r in group.get("evidence_ranking", [])}
        audit = {a["continuation_id"]: a for a in group.get("audit", [])}
        for cid in group.get("continuation_ids", []):
            e = self.ce.get(cid, {})
            r = ranking.get(cid, {})
            ov = e.get("overlap") or {}
            rels = self.rel_by_ce.get(cid, [])
            rel_txt = "；".join("%s %s cover %.2f/%.2f" % (
                rel.get("relation_id"), rel.get("relation"),
                rel.get("cover_frac_on_a") if rel.get("cover_frac_on_a") is not None else -1,
                rel.get("cover_frac_on_b") if rel.get("cover_frac_on_b") is not None else -1)
                for rel in rels) or "无重叠关系"
            sup = (e.get("supporting") or [])
            # 缺失列与 JSON 同源：normalize_evidence_fields（v2 口径，
            # 2026-12-12）：缺失列只写必需缺失，说明性缺失另列“说明”，
            # 完整度只由必需缺失决定；三者与 JSON 同一函数产出，
            # 生成时已断言与 ranking 一致。
            norm = normalize_evidence_fields(
                e, audit.get(cid, {}), r.get("missing_fields"),
                self.rel_by_ce, cid)
            assert_evidence_consistency(cid, norm, r)
            missing_txt = "；".join(norm["required"]) or "无"
            info_txt = "；".join(norm["informational"]) or "无"
            table_lines.append(
                "%s | %s | dist %.3f | BX切线 %s° | 弧切线 %s° | overlap A %s px / B %s px | %s | "
                "status %s | 完整度 %s | 缺失 %s | 说明 %s | supporting %d 条" % (
                    cid, e.get("kind"), e.get("dist_units") if e.get("dist_units") is not None else -1,
                    e.get("bx_tangent_diff_deg"), e.get("arc_tangent_diff_deg"),
                    ov.get("overlap_length_px_on_a"), ov.get("overlap_length_px_on_b"),
                    rel_txt, e.get("status"), norm["completeness"],
                    missing_txt, info_txt,
                    len(sup)))
        table_lines.append("人工真值：未标注（选项：合法连接 / 同一多分支节点 / 重复观测 / 错误连接 / 无法判断）——填 JSON 的 manual_truth.verdict。")
        table_wrapped = []
        for line in table_lines:
            table_wrapped.extend(wrap(sd, line, f_body if line.startswith("逐") else f_small,
                                      W - 2 * M))
        table_h = 30 + len(table_wrapped) * 34
        # --- compose ---
        total_h = (header_h + 20 + 50 + crops_h + 20 + 50 + schem.height
                   + 20 + 50 + focus_img.height + 20 + table_h + 40)
        card = Image.new("RGB", (W, total_h), "white")
        d = ImageDraw.Draw(card)
        y = 20
        d.text((M, y), header_lines[0], fill="black", font=f_title)
        y += 66
        for line in wrapped[1:]:
            d.text((M, y), line, fill="black", font=f_body)
            y += 40
        y += 10
        d.line([(M, y), (W - M, y)], fill="black", width=2)
        y += 20
        d.text((M, y), "① 两侧相邻块局部裁剪（窗口见标题行，叠加弧/BX/虚拟点/CE箭头；蓝框=块框，橙=重叠区）",
               fill="black", font=f_head)
        y += 50
        marks = None
        # markers drawn inside panels already; re-derive marker check list
        marks = self._marker_check(group)
        gy = y
        for row in range(grid_rows):
            gx = M
            for col in range(cols):
                idx = row * cols + col
                if idx >= len(crops):
                    break
                t, crop = crops[idx]
                tb = self.tile_bbox[t]
                cap = "%s  bbox [%.0f, %.0f, %.0f, %.0f]" % (t, tb[0], tb[1], tb[2], tb[3])
                d.text((gx, gy), cap, fill="black", font=f_body)
                card.paste(crop, (gx, gy + cap_h))
                gx += panel_w + 20
            gy += cap_h + crop_h + 20
        y = gy
        d.text((M, y), "② 全窗口示意图（全部候选弧 + BX + 虚拟点 + CE 箭头 + 块框/重叠区/坐标网格）",
               fill="black", font=f_head)
        y += 50
        card.paste(schem, (M, y))
        y += schem.height + 20
        d.text((M, y), "③ 焦点放大图（焦点包围盒外扩 %.0f 单位，相对示意图放大 %.2fx；与②同一画法）" % (
            config.CONFLICT_EVIDENCE_FOCUS_MARGIN_UNITS, focus_zoom),
            fill="black", font=f_head)
        y += 50
        card.paste(focus_img, (focus_x, y))
        y += focus_img.height + 20
        d.line([(M, y), (W - M, y)], fill="black", width=2)
        y += 16
        for i, line in enumerate(table_wrapped):
            d.text((M, y), line, fill="black",
                   font=f_body if i == 0 else f_small)
            y += 40 if i == 0 else 34
        return card, marks

    def _marker_check(self, group):
        out = []
        for bx_id in group.get("bx_ids", []):
            b = self.bx.get(bx_id)
            out.append({"bx_id": bx_id, "found": bool(b),
                        "point_drawing": b["drawing"] if b else None})
        return out


def load_inputs():
    stitch_path = _PROJECT_ROOT / config.CONFLICT_EVIDENCE_SOURCE_JSON
    stitch = json.loads(stitch_path.read_text(encoding="utf-8"))
    tile_bbox = {t["tile"]: t["bbox_drawing"] for t in stitch["tiles"]}
    tile_json_path = {t["tile"]: t["json_path"] for t in stitch["tiles"]}
    # BX map + tile work jsons（只读相关块）
    needed_tiles = set()
    for g in stitch["continuation_conflict_groups"]:
        for pair in g.get("tile_pairs", []):
            needed_tiles.update(pair)
    bx_map, tile_work = {}, {}
    for tile in sorted(needed_tiles):
        tj = json.loads((_PROJECT_ROOT / tile_json_path[tile]).read_text(encoding="utf-8"))
        tile_work[tile] = tj
        bc = tj.get("boundary_continuation", {})
        run_id = tj.get("run_id")
        for bxc in bc.get("boundary_crossings", []):
            full = "%s:%s:%s" % (run_id, tile, bxc["id"])
            bx_map[full] = {"drawing": bxc["drawing"],
                            "tangent": bxc.get("tangent_drawing"),
                            "sides": bxc.get("sides"), "tile": tile}
    ga_map = {a["global_arc_id"]: a.get("points_drawing", [])
              for a in stitch["global_arcs"]}
    ce_map = {e["continuation_id"]: e for e in stitch["continuation_edges"]}
    rel_by_ce = {}
    for rel in stitch.get("arc_overlap_relations", []):
        for cid in rel.get("continuation_ids", []):
            rel_by_ce.setdefault(cid, []).append(rel)
    return stitch, tile_bbox, tile_work, bx_map, ga_map, ce_map, rel_by_ce


README_TEMPLATE = """# 冲突证据卡（GPT 第十三轮复审任务 B）

生成：`code/make_conflict_evidence_cards.py`（参数只在 `code/config.py` 的
`CONFLICT_EVIDENCE_*` 区）。来源：`qa/stitch_pilot/stitch_result_65tiles.json`
（SHA256 见各 JSON 的 `source.stitch_result_sha256`）+ 各块 work JSON
（BX 坐标/切线/重叠带）+ 各块渲染图 `qa/tiles/<tile>/<tile>_full_8px.png`。
本卡只呈现证据，不自动选胜者；状态以 stitch_result 为准。

## 画法

- 窗口：每组全部附着点 / BX 点 / 虚拟投影点的包围盒，外扩
  `CONFLICT_EVIDENCE_CONTEXT_UNITS` = 60 图纸单位/侧（8px/单位下 = 480px/侧，
  高于 GPT 要求的边界两侧各 40–80px）；裁剪图按面板宽度等比显示，实测倍率
  见各 JSON 的 `window_note`（随窗口大小而变，非固定值；旧 `CONFLICT_EVIDENCE_UPSCALE`
  = 2x 文案失实，已于 2026-12-10 删除该常量并改写文案）。
- ① 局部裁剪：每个相关块一张，窗口∩块框；蓝框=块框，橙色虚线=与相关块的重叠区
  （取 work JSON `boundary_continuation.overlap_bands`），比例尺 10 图纸单位。
- ③ 焦点放大图：焦点包围盒外扩 `CONFLICT_EVIDENCE_FOCUS_MARGIN_UNITS`
  = __FOCUS_MARGIN__ 图纸单位（边长不足 `FOCUS_MIN_SPAN_UNITS` =
  __FOCUS_MIN_SPAN__ 单位时补到该值），
  与②同一画法、高度封顶 `FOCUS_MAX_HEIGHT_PX` = __FOCUS_MAX_HEIGHT__px；实测放大倍率
  写进标题行（随窗口大小而变，非固定 2x）。专治焦点标签堆叠与示意图留白。
- ④ 逐 CE 证据表：逐条 CE 的 dist/切线差/重叠指标/缺失项/说明项/supporting
  条数（字段口径见 JSON 字段节）。
- 坐标系：图纸坐标，x 向右、y 向上；块渲染图按 `px=(x-x1)*8, py=(y2-y)*8` 换算
  （每块 bbox 取自 stitch_result 的 tiles 表，不读全局默认值）。

## JSON 字段（与图同名，`<CGxxx>_evidence.json`）

- `card_version`：`v2-20261212`（v1 是 2026-12-10 版，见
  `conflict_evidence_cards_20261210/`，原始证据不覆盖）。
- `window_drawing` / `focus_points_drawing`：窗口与焦点坐标；`tiles`：相关块 bbox、
  渲染图路径、与相关块的重叠带；`bx_list`：BX 全 ID、坐标、切线、所在块。
- `continuation_edges[]`（逐条 CE）：`dist_units`、`bx_tangent_diff_deg`、
  `arc_tangent_diff_deg`、两端到 BX 距离、`curve_overlap`（两侧重叠长度/区间/
  歧义标志 + 匹配的 `arc_overlap_relations`：relation、cover_frac、并集长度、
  方向对应）、`evidence_completeness`、`missing_fields`（只含必需缺失，
  与 `evidence_ranking` 同源，生成时已断言一致）、
  `informational_missing_fields`（说明性缺失：through_arc 的 bx_b 缺失、
  supporting 为空、无重叠关系；不降低完整度）、`supporting_sources`、
  `duplicate_observation_relations`（与其他 CE 共享局部弧观测或 BX 的关系）。
- `manual_truth`：人工真值，默认 `verdict="未标注"`，选项：合法连接 / 同一多分支节点 /
  重复观测 / 错误连接 / 无法判断；标注时填 `annotator` / `annotated_at` / `confidence` / `note`。
- `marker_check`：图中 BX 标注是否找到坐标的核对清单；找不到的 BX 在 JSON 里
  `found_in_tile_work_json=false`、图上无菱形，须先查 work JSON 再裁决。

## 自查

脚本跑完自动核对：22 组每组 PNG+JSON 齐全、PNG 可打开、JSON 可解析、
`manual_truth.verdict` 初始均为“未标注”、JSON 的 CE 清单与 stitch_result 的
`continuation_ids` 一致、逐 CE 必需缺失与 ranking 一致（生成时已断言）。
注意：这里的“齐全”只证明生成运行时的产物，不证明当前 Git 提交包含全部
PNG——入仓清点见同目录 `manifest.json`（JSON 数、PNG 数、可解码数、CE 数、
tile 数、人工真值状态、远程 base64 入仓状态、SHA256）。抽查方法：打开 PNG
看字是否溢出、线是否落在正确位置、ID 是否与 JSON / stitch_result 的 audit 一致。
"""


def main():
    stitch, tile_bbox, tile_work, bx_map, ga_map, ce_map, rel_by_ce = load_inputs()
    out_dir = _PROJECT_ROOT / config.CONFLICT_EVIDENCE_OUT_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    builder = CardBuilder(stitch, tile_bbox, tile_work, bx_map, ga_map, ce_map, rel_by_ce)
    groups = sorted(stitch["continuation_conflict_groups"],
                    key=lambda g: g["conflict_group_id"])
    assert len(groups) == 22, "冲突组不是 22 组：%d" % len(groups)
    # 样例模式：只生成命令行指定的组（先做样例修复、看图验收后再全量生成）
    only = [a for a in sys.argv[1:] if a.startswith("CG")]
    if only:
        groups = [g for g in groups if g["conflict_group_id"] in only]
        assert groups, "指定的组不存在：%s" % only
    problems = []
    for group in groups:
        gid = group["conflict_group_id"]
        try:
            card, marks = builder.build_card(group)
            img_name = "%s_evidence.png" % gid
            json_name = "%s_evidence.json" % gid
            card.save(out_dir / img_name)
            win, focus_pts = builder.window(group)
            data = builder.build_json(group, win, focus_pts, img_name, marks)
            (out_dir / json_name).write_text(
                json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            print("%s: %d tiles, %d CEs, %d BX, window %s -> %s + %s" % (
                gid, len(builder.involved_tiles(group)),
                len(group.get("continuation_ids", [])),
                len(group.get("bx_ids", [])),
                [round(v, 1) for v in win], img_name, json_name))
        except Exception as exc:  # noqa: BLE001 - 汇总后统一报错
            problems.append((gid, repr(exc)))
            print("%s FAILED: %r" % (gid, exc))
    # README 里的焦点参数必须读 config 值，不得硬编码（冷读 Y-1，
    # 2026-12-12：模板曾写死 30 单位/1000px，与 config 的 20/1400 不符）
    readme = (README_TEMPLATE
              .replace("__FOCUS_MARGIN__",
                       "%.0f" % config.CONFLICT_EVIDENCE_FOCUS_MARGIN_UNITS)
              .replace("__FOCUS_MIN_SPAN__",
                       "%.0f" % config.CONFLICT_EVIDENCE_FOCUS_MIN_SPAN_UNITS)
              .replace("__FOCUS_MAX_HEIGHT__",
                       "%d" % config.CONFLICT_EVIDENCE_FOCUS_MAX_HEIGHT_PX))
    (out_dir / "README.md").write_text(readme, encoding="utf-8")
    # ---- 自查 ----
    for group in groups:
        gid = group["conflict_group_id"]
        png = out_dir / ("%s_evidence.png" % gid)
        js = out_dir / ("%s_evidence.json" % gid)
        if not png.is_file() or not js.is_file():
            problems.append((gid, "产物缺失"))
            continue
        with Image.open(png) as im:
            im.verify()
            if im.size[0] < 1000 or im.size[1] < 500:
                problems.append((gid, "图尺寸异常 %s" % (im.size,)))
        data = json.loads(js.read_text(encoding="utf-8"))
        if data["manual_truth"]["verdict"] != "未标注":
            problems.append((gid, "真值默认值不是未标注"))
        got = [c["continuation_id"] for c in data["continuation_edges"]]
        if got != list(group.get("continuation_ids", [])):
            problems.append((gid, "CE 清单与 stitch_result 不一致 %s vs %s" % (
                got, group.get("continuation_ids"))))
        for c in data["continuation_edges"]:
            for key in ("dist_units", "bx_tangent_diff_deg",
                        "arc_tangent_diff_deg", "curve_overlap",
                        "missing_fields", "informational_missing_fields",
                        "supporting_sources"):
                if key not in c:
                    problems.append((gid, "%s 缺字段 %s" % (c["continuation_id"], key)))
            # v2 口径自查：必需缺失与 ranking 一致、完整度只由必需缺失决定
            rk = {r["continuation_id"]: r for r in data["evidence_ranking"]}
            r = rk.get(c["continuation_id"], {})
            if sorted(c["missing_fields"]) != sorted(
                    {("%s缺失" % k) for k in (r.get("missing_fields") or [])}):
                problems.append((gid, "%s 必需缺失与 ranking 不一致" % c["continuation_id"]))
            if c["evidence_completeness"] != r.get("evidence_completeness"):
                problems.append((gid, "%s 完整度与 ranking 不一致" % c["continuation_id"]))
            if c["missing_fields"] and c["evidence_completeness"] == "complete":
                problems.append((gid, "%s 必需缺失非空却标 complete" % c["continuation_id"]))
    print("自查：%d 组，问题 %d 项" % (len(groups), len(problems)))
    for gid, msg in problems:
        print("  PROBLEM %s: %s" % (gid, msg))
    if problems:
        raise SystemExit(1)
    print("完成：%s" % out_dir)


if __name__ == "__main__":
    main()
