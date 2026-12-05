# -*- coding: utf-8 -*-
"""Q5~Q11 语义定版纯函数（2026-12-05 用户语音看图定，需求 v8；
2026-12-05 21:15-21:29 逐图确认 8 项定版，需求 v9）。

只做判据与切段的纯计算，不读图、不读 DXF、不改输入：
- judge_n_node：Q5 节点条件（线汇合/交叉在一起的点；带 N 编号的
  度数2点保留作分段点，如 N58/N7；无编号度数2是过路点）。
- find_cut_index / split_arc_pixels：IPS（Q8）/卡扣（Q9）分段点
  在弧像素链上的切点定位与切分（太远/太近弧端不切）。
- is_segment_point_label：IPS/C 编号是否为分段点（圈内 C/C1 两种
  包覆物代码例外，Q1）。
- length_caliber：Q11 口径（两点间段长、mm、不含点外余量；
  口径已定但确定长度转人工确认，R42）。
- merge_point_labels：一点两名（IP21/IPS04 同一小圈只建一个节点、
  两名都记；同类两名冲突待确认）。
- judge_ip_port_count：Q7 判法（按图上实际小圈数现场判断，IP
  名称没有规律、不按名字推断）。
- judge_ground_endpoint：Q10 接地两种画法（M6 圆环认孔心、小圈
  认圆心，都算路径终点）。
- judge_eyelet_cut：拼接层眼圈切点竞争判据（C02/GN002 型：两弧
  投影相近且投影点不重合时拒识不切，R24；双生弧投影重合时切）。

参数全在 config.py。逐例依据：docs/Q5Q11逐例真值表_20261205.md、
docs/待确认队列_给图确认_20261205.md。
"""
import math

import config


def judge_n_node(degree, has_n_label):
    """Q5 节点判断。返回 dict(is_node, kind, reason)。

    degree：该点关联弧数（骨架/逻辑图度数）。
    has_n_label：是否有 Nxx 编号（OCR 绑定或 N 锚点）。
    判据（用户 2026-12-05 定）：线汇合/交叉在一起（degree>=3）是
    节点；degree==2 且带 N 编号保留作分段点（N58/N7）；degree==2
    无编号是过路点（图面合并、数据保留）；degree<=1 无编号不是
    节点。坐标口径不在本函数（这张图汇合点在圆心取圆心，由调用方
    按锚点中心记录）。"""
    if degree >= 3 and config.SEM_Q5_CONVERGENCE_NODE:
        return {"is_node": True, "kind": "分支点",
                "reason": "线汇合/交叉在一起（度数>=3），Q5"}
    if degree == 2 and has_n_label and config.SEM_N_DEGREE2_RETAIN:
        return {"is_node": True, "kind": "分段点",
                "reason": "带N编号度数2保留作分段点（N58/N7），Q5"}
    if degree == 2:
        return {"is_node": False, "kind": "过路点",
                "reason": "度数2无编号，图面合并数据保留（R5）"}
    if has_n_label:
        # Q5 只定了度数>=3 汇合与度数2保留；度数<=1 带 N 编号
        # 无真值例，不判分段点，待人工确认（审查🟡-4）。
        return {"is_node": False, "kind": "待确认",
                "reason": "带N编号但度数<=1，Q5未覆盖，待人工确认"}
    return {"is_node": False, "kind": "非节点",
            "reason": "度数<=1且无编号"}


def is_segment_point_label(category, normalized):
    """IPS/C 编号是否为分段点（Q8/Q9）。

    圈内 C 与 C1 是两种包覆物代码（Q1，2026-12-05 21:28 定），
    都不作卡扣切段；卡扣标号 Cxx 带数字（如 C67）是分段点。
    """
    if category == "IPS":
        return bool(config.SEM_IPS_SEGMENT_POINT)
    if category == "C":
        if normalized in config.SEM_COVER_CODES_NO_CUT:
            return False
        return bool(config.SEM_CLIP_SEGMENT_POINT)
    return False


def _bfs_dist(pset, src):
    dist = {src: 0}
    frontier = [src]
    while frontier:
        nxt = []
        for (y, x) in frontier:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in pset and q not in dist:
                        dist[q] = dist[(y, x)] + 1
                        nxt.append(q)
        frontier = sorted(nxt)
    return dist


def arc_pixels_connected(pixels):
    """像素集是否单连通域（8 邻域）。断链弧不切（审查🟡R-1）。"""
    pts = [tuple(p) for p in pixels]
    if len(pts) <= 1:
        return True
    return len(_bfs_dist(set(pts), pts[0])) == len(set(pts))


def order_arc_pixels(pixels, start_xy=None):
    """把弧像素集按路径顺序排成链（顺序无关，审查🔴-2）。

    生产像素是 np.nonzero 光栅序、bind2 合并弧更是无序拼接，
    按下标切会串段。本函数用像素图距离排序。方向锚定弧端
    （审查🔴R-1）：start_xy=(x,y) 为弧 k1 端节点坐标时，以距
    它最近的像素为链头 BFS 排序，保证切后 pa 恒属 k1 侧；
    不给 start_xy 时双 BFS 找最远端为链头（方向任意，仅供
    无端点信息处）。断链/孤立像素排末尾不丢。确定性排序。"""
    pts = [tuple(p) for p in pixels]
    if len(pts) <= 2:
        return pts
    pset = set(pts)
    if start_xy is not None:
        sx, sy = start_xy
        end_a = min(sorted(pset), key=lambda p: (p[1] - sx) ** 2 + (p[0] - sy) ** 2)
    else:
        d0 = _bfs_dist(pset, pts[0])
        end_a = max(sorted(d0), key=lambda p: d0[p])
    da = _bfs_dist(pset, end_a)
    return sorted(pts, key=lambda p: (da.get(p, 1 << 30), p))


def find_cut_index(pixels, cx, cy, tol_px, end_margin_px=None, start_xy=None):
    """弧像素链上距 (cx,cy) 最近的像素下标。返回 (idx, dist) 或 None。

    pixels 为 [(y,x),...]（与 trace/bind 链同格式，可无序）。
    先 order_arc_pixels 沿路径排序再定位（start_xy 锚 k1 端），
    idx 为排序后下标（split_arc_pixels 同口径）。断链（多连通
    域）不切（审查🟡R-1）。dist>tol_px 或 idx 太近弧端时不切。"""
    if end_margin_px is None:
        end_margin_px = config.SEM_CUT_END_MARGIN_PX
    if not pixels:
        return None
    if not arc_pixels_connected(pixels):
        return None
    ordered = order_arc_pixels(pixels, start_xy=start_xy)
    best_i, best_d2 = None, None
    for i, (y, x) in enumerate(ordered):
        d2 = (x - cx) ** 2 + (y - cy) ** 2
        if best_d2 is None or d2 < best_d2:
            best_i, best_d2 = i, d2
    dist = math.sqrt(best_d2)
    if dist > tol_px:
        return None
    if best_i < end_margin_px or best_i > len(ordered) - 1 - end_margin_px:
        return None
    return best_i, round(dist, 1)


def split_arc_pixels(pixels, idx, start_xy=None):
    """在 idx 处切弧像素链为两段（切点像素两段共享，与 trace4 同式）。

    idx 为 order_arc_pixels 排序后的下标（find_cut_index 同口径，
    start_xy 须与定位时一致）；本函数内部同法排序，保证无序
    输入也切在路径两侧且 pa 属 start_xy（k1）侧。"""
    ordered = order_arc_pixels(pixels, start_xy=start_xy)
    return ordered[:idx + 1], ordered[idx:]


def length_caliber():
    """Q11 长度口径（v9 定版）。

    数字=两点间段长、单位 mm、不含点外余量（2026-12-05 21:21：
    IP76 小圈向上无线，205 就是 N4→IP76 段长）。口径已定不等于
    自动确定：确定长度仍须人工确认转换（R41/R42），算法不自动
    放行，状态上限仍是候选绑定。
    """
    return {
        "unit": config.LENGTH_UNIT,
        "caliber": config.LENGTH_CALIBER,
        "end_allowance_confirmed": config.LENGTH_END_ALLOWANCE_CONFIRMED,
        "includes_end_allowance": config.LENGTH_INCLUDES_END_ALLOWANCE,
        "determined_allowed": False,
        "max_status": "候选绑定",
        "basis": "Q11已定2026-12-05：数字=两点间段长、单位mm；"
                 "2026-12-05 21:21 补定不含点外余量（IP76向上无线，"
                 "205=N4→IP76）；转确定仍须人工确认（R42）",
    }


def merge_point_labels(existing, new):
    """一点两名判据（2026-12-05 21:16 定：IP21/IPS04 同一小圈）。

    existing/new 为 (normalized, category) 或 None。返回 dict：
    action=bind（无旧名，直接绑）/ alias（只限已确认组合
    IP+IPS 同点，只建一个节点、两名都记）/ conflict（同类别
    两名或未确认的异类组合，不覆盖、待确认）/ duplicate
    （同名重复，不重复绑）。审查收窄（2026-12-05 双审）：
    用户只确认了 IP+IPS 一例，N+IP/N+IPS/N+C/IPS+C 等异类
    同点未定版，一律 conflict 待确认，不泛化放行。
    """
    if existing is None:
        return {"action": "bind", "labels": [new[0]]}
    if existing[0] == new[0]:
        return {"action": "duplicate", "labels": [existing[0]]}
    if frozenset((existing[1], new[1])) == frozenset(("IP", "IPS")) \
            and config.SEM_ONE_POINT_TWO_NAMES:
        return {"action": "alias", "labels": [existing[0], new[0]]}
    return {"action": "conflict", "labels": [existing[0], new[0]]}


def judge_ip_port_count(circle_count):
    """Q7 判法（2026-12-05 21:25 定）：IP 点数按图上实际小圈数
    现场判断，名称没有规律、不按名字推断。

    circle_count：该 IP 在图上实际画出的小圈（接入点）个数。
    返回 dict(port_count, status, reason)。0 个小圈时没找到接入
    点证据，待确认（Q6 没圆情况未定版，不猜框边）。
    """
    if circle_count is None or circle_count <= 0:
        return {"port_count": 0, "status": "待确认",
                "reason": "图上未见小圈接入点，Q6没圆情况未定版，不猜"}
    if not config.SEM_Q7_PORT_COUNT_CONFIRMED:
        return {"port_count": int(circle_count), "status": "待确认",
                "reason": "Q7判法开关未开，点数只记待确认"}
    return {"port_count": int(circle_count), "status": "候选",
            "reason": "按图上实际小圈数现场判断，名称不推断（Q7）"}


def judge_ground_endpoint(symbol_kind):
    """Q10 接地终点判据（2026-12-05 21:20 定两种画法都算）。

    symbol_kind="ring_terminal"：M6 圆环端子，终点认孔心
    （例 N55→G-FM-1_T1=100）；"small_circle"：小圈⊙，终点认
    圆心（例 N17→G-FM-3_T2=55）。其它形状不判接地，待确认。
    本函数只判语义，像素检测不在此（现状见落地报告残留）。
    注意（审查🟡-3）：本判据尚无生产调用方（anchors 无圆环
    端子检测），属判据库，管线行为未变，不冒充已接线。
    """
    if symbol_kind == "ring_terminal" and config.SEM_GROUND_RING_TERMINAL:
        return {"is_ground_endpoint": True, "basis": "M6圆环孔心",
                "reason": "接地画法一：圆环端子认孔心（Q10）"}
    if symbol_kind == "small_circle" and config.SEM_GROUND_SMALL_CIRCLE:
        return {"is_ground_endpoint": True, "basis": "小圈圆心",
                "reason": "接地画法二：小圈⊙认圆心（Q10）"}
    return {"is_ground_endpoint": False, "basis": None,
            "reason": "非已定接地画法，不判接地，待确认"}


def judge_eyelet_cut(dist_best, dist_second, proj_sep_units,
                     attach_max_units, close_ratio, twin_tol_units):
    """拼接层眼圈切点竞争判据（stitch node_cuts 用，R24）。

    dist_best/dist_second：眼中心到最近/次近全局弧的投影距离
    （图纸单位）；proj_sep_units：两弧投影点间距。返回
    dict(cut, reason)。规则与原 stitch 内联逻辑一致：最近弧超
    attach 上限不切；次近与最近相近（<=最近*close_ratio 且次近
    <=attach 上限）时，若两投影点近乎重合（<=twin_tol）是同一
    物理线的双生弧、切最近弧，否则两弧竞争拒识不切（C02/GN002
    型：dist 2.03/2.04、投影点距 2.85 单位，拒识残留）。
    """
    if dist_best is None or dist_best > attach_max_units:
        return {"cut": False, "reason": "眼中心距最近弧超上限，不强挂"}
    if dist_second is not None and dist_second <= dist_best * close_ratio \
            and dist_second <= attach_max_units:
        if proj_sep_units is not None and proj_sep_units <= twin_tol_units:
            return {"cut": True,
                    "reason": "双生弧投影重合，切最近弧（消费映射去重）"}
        return {"cut": False, "reason": "两弧投影相近待确认，不强选（R24）"}
    return {"cut": True, "reason": "最近弧明确，切段（Q9）"}
