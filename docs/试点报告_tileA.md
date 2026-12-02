# 试点报告：tileA小网（x26400~26800, y550~850）

- 日期：2026-12-02 02:44（运行时间戳 20261202_023759）
- 依据：工程技术需求v2 / 实现方案描述v2；真值 `code/truth_tileA.json`（算法运行前人工看图冻结，坐标为看图估读、容差25单位）
- 机器结果与人工手读分开标：真值为人工手读，识别结果为机器跑出。

## 1. 计数
- 遮表矩形数：12（见 qa/tileA_mask_overlay.png）
- 骨架：{"removed_small_components": 171, "skeleton_px": 79372, "junction_clusters": 527, "endpoints": 1736, "arcs_kept": 723, "arcs_dropped_short": 3275, "spur_arcs": 163}
- 节点 489，段 560，段上点 4，待确认 250

## 2. 五项指标（R30，误连优先R31）
- 节点精确率 0.027 / 召回率 1.000（TP=13 FP=476 FN=0）
- 路径边精确率 0.000 / 召回率 0.000（TP=0，**误连FP=404**，FN=9，可比真值边=9，机器边=404）
- 长度标注认出率 0.593（16/27）
- OCR编号认出率 0.955（21/22）
- 拒识率 0.980（1028/1049）

## 3. 错误清单
- 漏检真值节点：无
- 多检机器节点数：476（ND001、ND002、ND003、ND004、ND005、ND006、ND007、ND008、ND009、ND010、ND011、ND012、ND013、ND014、ND015、ND016、ND017、ND018、ND019、ND020）
- 误连边数：404
- 漏检可比边：N11-IP65、N11-N12、N23-IP23、N23-N12、N4-IP76、N4-N51、N6-N58、N6-N7、N7-IP83
- 长度标注未认出：140、20、205、30、55、72、82、95
- 编号未认出：C01

## 4. 校验（R4~R8/R19/R20）
- R4_two_ends：{"pass": false, "bad": ["SEG040", "SEG041", "SEG043", "SEG045", "SEG060", "SEG086", "SEG087", "SEG088", "SEG090", "SEG096", "SEG113", "SEG119", "SEG120", "SEG121", "SEG124", "SEG125", "SEG126", "SEG145", "SEG163", "SEG164", "SEG168", "SEG170", "SEG181", "SEG186", "SEG195", "SEG196", "SEG199", "SEG20
- R5_branch_degree：{"pass": false, "bad": ["ND079(N51,deg=1)"]}
- R6_no_self_loop：{"pass": true, "bad": []}
- R7_length_source：{"pass": true, "bad": []}
- R8_label_unique：{"pass": true, "duplicates": []}
- R19_dangling_ends：{"count": 319, "nodes": ["ND001", "ND002", "ND003", "ND004", "ND005", "ND006", "ND020", "ND023", "ND024", "ND025", "ND026", "ND028", "ND029", "ND030", "ND042", "ND044", "ND045", "ND048", "ND052", "ND055", "ND056", "ND057", "ND059", "ND060", "ND061", "ND062", "ND063", "ND064", "ND065", "ND067", "ND07
- R19_duplicate_edges：{"count": 44, "segs": ["SEG049", "SEG050", "SEG051", "SEG052", "SEG053", "SEG061", "SEG094", "SEG128", "SEG133", "SEG136", "SEG137", "SEG138", "SEG147", "SEG155", "SEG160", "SEG161", "SEG184", "SEG185", "SEG234", "SEG235", "SEG267", "SEG269", "SEG316", "SEG318", "SEG320", "SEG352", "SEG357", "SEG358
- R19_components：{"count": 176, "sizes": [55, 34, 14, 13, 12, 11, 10, 9, 4, 3, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2
- R20_unlabeled_junctions：{"count": 215, "nodes": ["ND007", "ND008", "ND009", "ND010", "ND011", "ND012", "ND013", "ND014", "ND015", "ND016", "ND017", "ND018", "ND019", "ND020", "ND021", "ND022", "ND027", "ND028", "ND031", "ND032", "ND033", "ND034", "ND035", "ND036", "ND037", "ND038", "ND039", "ND040", "ND041", "ND043", "ND04

## 5. 稳定性（R22：Otsu vs 固定阈值170）
- 主跑节点/段：489/560；对比组节点/段：478/555
- 主跑骨架统计：{"removed_small_components": 171, "skeleton_px": 79372, "junction_clusters": 527, "endpoints": 1736, "arcs_kept": 723, "arcs_dropped_short": 3275, "spur_arcs": 163}
- 对比组骨架统计：{"removed_small_components": 123, "skeleton_px": 79777, "junction_clusters": 545, "endpoints": 1791, "arcs_kept": 713, "arcs_dropped_short": 3255, "spur_arcs": 158}

## 6. 待确认/未识别清单（节选，全量见参数表JSON）
- {"kind": "label_ambiguous_node", "text": "IPS15", "candidates": ["('E', 430)", "('J', 181)"], "dists_px": [7.2, 8.4]}
- {"kind": "label_ambiguous_node", "text": "IPS10", "candidates": ["('E', 114)", "('E', 165)"], "dists_px": [9.7, 10.3]}
- {"kind": "label_ambiguous_node", "text": "N23", "candidates": ["('E', 1212)", "('E', 1218)"], "dists_px": [8.1, 8.2]}
- {"kind": "label_ambiguous_node", "text": "IPS11", "candidates": ["('E', 65)", "('E', 91)"], "dists_px": [8.6, 9.9]}
- {"kind": "label_ambiguous_node", "text": "IP21", "candidates": ["('E', 1303)", "('E', 1316)"], "dists_px": [6.0, 8.0]}
- {"kind": "label_ambiguous_node", "text": "N58", "candidates": ["('E', 602)", "('E', 591)"], "dists_px": [7.2, 9.4]}
- {"kind": "label_ambiguous_node", "text": "IP76", "candidates": ["('E', 308)", "('E', 292)"], "dists_px": [6.3, 8.1]}
- {"kind": "label_ambiguous_node", "text": "N6", "candidates": ["('J', 185)", "('E', 432)"], "dists_px": [5.6, 7.8]}
- {"kind": "label_ambiguous_node", "text": "IPS10", "candidates": ["('E', 437)", "('J', 182)"], "dists_px": [7.1, 7.9]}
- {"kind": "label_no_node", "text": "IP23", "nearest_px": 370.2}
- {"kind": "label_ambiguous_node", "text": "N7", "candidates": ["('E', 650)", "('E', 615)"], "dists_px": [7.4, 8.3]}
- {"kind": "label_ambiguous_node", "text": "IPS04", "candidates": ["('E', 1318)", "('E', 1325)"], "dists_px": [7.0, 8.2]}
- {"kind": "label_ambiguous_node", "text": "C19", "candidates": ["('J', 436)", "('E', 1308)"], "dists_px": [6.3, 7.4]}
- {"kind": "label_ambiguous_node", "text": "N11", "candidates": ["('E', 476)", "('E', 441)"], "dists_px": [7.1, 8.1]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 559)", "('E', 533)"], "dists_px": [5.0, 7.0]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 535)", "('E', 523)"], "dists_px": [5.7, 6.7]}
- {"kind": "label_ambiguous_node", "text": "C04", "candidates": ["('E', 914)", "('J', 311)"], "dists_px": [10.7, 11.4]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 1684)", "('E', 1682)"], "dists_px": [5.6, 6.8]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 1277)", "('E', 1278)"], "dists_px": [5.2, 6.5]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 935)", "('E', 939)"], "dists_px": [4.5, 6.5]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 541)", "('E', 540)"], "dists_px": [4.7, 5.7]}
- {"kind": "label_ambiguous_node", "text": "C02", "candidates": ["('E', 877)", "('E', 853)"], "dists_px": [8.6, 9.9]}
- {"kind": "label_ambiguous_node", "text": "C1", "candidates": ["('E', 538)", "('E', 539)"], "dists_px": [5.7, 6.5]}
- {"kind": "length_conflict", "arc_index": 9, "values": ["21", "1"]}
- {"kind": "length_conflict", "arc_index": 13, "values": ["8", "8"]}
- {"kind": "length_conflict", "arc_index": 14, "values": ["8", "8"]}
- {"kind": "length_conflict", "arc_index": 15, "values": ["8", "8"]}
- {"kind": "length_conflict", "arc_index": 21, "values": ["15", "16"]}
- {"kind": "length_conflict", "arc_index": 22, "values": ["15", "16"]}
- {"kind": "length_conflict", "arc_index": 23, "values": ["15", "16"]}
- {"kind": "length_conflict", "arc_index": 37, "values": ["40", "20", "1"]}
- {"kind": "segment_end_count", "seg_id": "SEG040", "n_end_nodes": 0}
- {"kind": "segment_end_count", "seg_id": "SEG041", "n_end_nodes": 0}
- {"kind": "segment_end_count", "seg_id": "SEG043", "n_end_nodes": 0}
- {"kind": "segment_end_count", "seg_id": "SEG045", "n_end_nodes": 0}
- {"kind": "length_conflict", "arc_index": 50, "values": ["40", "20", "1"]}
- {"kind": "length_conflict", "arc_index": 51, "values": ["20", "1"]}
- {"kind": "length_conflict", "arc_index": 53, "values": ["21", "1"]}
- {"kind": "segment_end_count", "seg_id": "SEG060", "n_end_nodes": 0}
- {"kind": "length_conflict", "arc_index": 62, "values": ["8", "8"]}

## 7. 已知局限（如实写）
- 真值坐标为看图估读，节点匹配容差25单位；边对比只统计两端均匹配上的可比边，段上点（IPS/C）切分口径未确认，真值边与机器段口径不同，边指标为保守估计。
- 连接器外形图内部线条未做端头团收束，团内分支一律待确认（R20），会拉低节点精确率。
- 中文渲染为方框，中文功能名未识别（Q4）；只认英文/数字/编号。
- 长度绑定用距离+字向，冲突不自动选；像素量测未冒充长度，长度单位标未确认（Q2）。
- 独立验证区（R32）本轮未跑，试点结论不外推全图。

## 8. 来源链（R25）
- 源DXF哈希：f35038e02c828bbdc3609a95729f9ea548ba426c93a9863839f417c5dc8c6d21
- 渲染：{"source_dxf": "/home/hatch/workspace/harness_2d_reverse/input/unpacked/yibiao.dxf", "source_sha256": "f35038e02c828bbdc3609a95729f9ea548ba426c93a9863839f417c5dc8c6d21", "bbox_drawing": [26400.0, 550.0, 26800.0, 850.0], "px_per_unit": 8.0, "width_px": 3200, "height_px": 2400, "off_layers": [], "font_fix": "DejaVuSans.ttf forced on draw_doc styles (visual_tracer render.py)", "renderer": "visual_tra
- OCR原始结果：qa/work_tileA/ocr_raw.json（含框/角度/置信度/原文）
- 叠加图：qa/tileA_overlay_full.png、qa/tileA_overlay_zoom_N6.png；遮罩图：qa/tileA_mask_overlay.png
- 参数表：output/tileA_params_20261202_023759.json/.xlsx
- 纯视觉审计：仅render_tile.py经visual_tracer/render.py碰DXF且只输出PNG+render.json；zone/trace_tile/ocr_tile/bind/check/truth_eval不import ezdxf、不读DXF实体。

## 9. 补充分析（运行后追加，真值未改）

- 链连通核查（机器图上两匹配节点间是否存在路径）：可比真值边9条，链连通3条（N6-N58、N6-N7、N23-IP23），未连通6条（N4-IP76、N4-N51、N7-IP83、N11-IP65、N11-N12、N23-N12）。断裂主因：156条段端数≠2被拒识分流、分支簇未合并、遮罩切断连接器处线条。
- 编号绑定：OCR认出21/22个真值编号，但绑到正确节点的只有1/13（IP23）；22条编号因候选相近进待确认（label_ambiguous_node）——假节点太密导致拒识。下一步：编号绑定前先按度数/符号过滤候选。
- 长度来源分布：标注22段、未识别538段；长度冲突71处（一段多字，未自动选）。
- 段上点只记到4个（C12、C18、C1×2）；IPS编号多因候选相近未绑上。注意：圈内C1被归入C类（卡扣），与Q1覆盖代码混淆，待Q1确认后改分类。
- 遮罩误伤：IP76、IP80连接器外形被判表格遮掉（测量点⊙在遮罩外保留）；IP23连接器与IP51表合并成大矩形。主干路径未被遮断（叠加图核）。
- 结论：本轮试点证明OCR认字可用（编号95.5%），骨架能跟住主干线，但**工程段合并与节点过滤未做**，节点精确率2.7%、边直连TP=0，不达验收。下一步先做：文字笔画剔除、符号团收束、度数2链合并、候选过滤后再绑编号，然后重跑本块（真值不变）。

## 10. 第二轮改进（2026-12-02 03:00，运行时间戳 20261202_025745）

真值未改（code/truth_tileA.json冻结），同块同真值重跑。本轮四项：文字擦除（OCR旋转框）、符号团过滤+短弧收缩、度数2链合并（带N/IP标签节点不合并）、编号绑定候选只留逻辑节点。

### 10.1 新旧五项指标对比

| 指标 | 首跑 | 第二轮 |
|---|---|---|
| 节点数/段数 | 489/560 | 39/31 |
| 节点精确率/召回率 | 0.027/1.000 (TP=13 FP=476) | 0.308/0.923 (TP=12 FP=27 FN=1) |
| 边精确率/召回率 | 0.000/0.000 (TP=0 误连FP=404) | 0.194/0.750 (TP=6 误连FP=25 FN=2，可比边=8，机器边=31) |
| 长度标注认出率 | 0.593 | 0.593 (16/27) |
| OCR编号认出率 | 0.955 | 0.955 (21/22) |
| 拒识率 | 0.980 | 0.886 (62/70) |

### 10.2 追踪/绑定统计
- trace2：{"removed_small_components": 84, "skeleton_px": 19310, "junction_clusters_raw": 98, "endpoints": 101, "arcs_raw": 118, "arcs_dropped_short": 441, "spur_arcs": 13, "blob_components_dropped": 172, "small_skeleton_components_dropped": 137, "text_erase_breaks": 55, "contracted_short_arcs": 60, "distance_merged_pairs": 176, "selfloop_arcs_dropped": 67, "isolated_loop_arcs_dropped": 0, "logical_junction_nodes": 30, "arcs_after_contract": 51}
- bind2：{"degree2_merged": 9, "labels_bound": 13, "arcs_before_merge": 40, "arcs_after_merge": 31}
- 符号团剔除域数：172（明细见参数表JSON blob_zones）；文字擦除断口待确认：55

### 10.3 错误清单变化
- 漏检真值节点：IP83
- 多检机器节点数：27（ND001、ND002、ND003、ND004、ND007、ND008、ND009、ND011、ND012、ND013、ND014、ND015、ND016、ND017、ND019、ND023、ND024、ND025、ND027、ND028）
- 误连边数：25（首跑404）
- 漏检可比边：N23-IP23、N23-N12
- 长度标注未认出：140、20、205、30、55、72、82、95
- 编号未认出：C01

### 10.4 校验（R4~R8/R19/R20）
- R4_two_ends：{"pass": true, "bad": []}
- R5_branch_degree：{"pass": false, "bad": ["ND018(N58,deg=2)", "ND026(N7,deg=2)"]}
- R6_no_self_loop：{"pass": true, "bad": []}
- R7_length_source：{"pass": true, "bad": []}
- R8_label_unique：{"pass": true, "duplicates": []}
- R19_dangling_ends：{"count": 25, "nodes": ["ND001", "ND002", "ND003", "ND004", "ND008", "ND009", "ND011", "ND012", "ND013", "ND016", "ND017", "ND019", "ND021", "ND022", "ND023", "ND025", "ND028", "ND030", "ND031", "ND032", "ND033", "ND034", "ND037", "ND038", "ND039"]}
- R19_duplicate_edges：{"count": 0, "segs": []}
- R19_components：{"count": 8, "sizes": [23, 3, 3, 2, 2, 2, 2, 2]}
- R20_unlabeled_junctions：{"count": 5, "nodes": ["ND003", "ND004", "ND014", "ND031", "ND033"]}

### 10.5 稳定性双组（GPT第二轮要求：分开测）
- 组T 固定8px变阈值（Otsu主跑 vs 固定170）：节点/段 39/31 vs 42/32；指标 {"node_precision": 0.286, "node_recall": 0.923, "edge_precision": 0.188, "edge_recall": 0.75, "edge_tp": 6, "edge_fp_false_connections": 26, "length_label_accuracy": 0.593, "ocr_label_accuracy": 0.955, "refusal_rate": 0.892}
- 组T骨架统计：{"removed_small_components": 80, "skeleton_px": 19564, "junction_clusters_raw": 98, "endpoints": 104, "arcs_raw": 120, "arcs_dropped_short": 457, "spur_arcs": 14, "blob_components_dropped": 175, "small_skeleton_components_dropped": 141, "text_erase_breaks": 55, "contracted_short_arcs": 60, "distance_merged_pairs": 167, "selfloop_arcs_dropped": 68, "isolated_loop_arcs_dropped": 0, "logical_junction_nodes": 32, "arcs_after_contract": 52}
- 组R 固定Otsu变分辨率（8px vs 4px）：节点/段 39/31 vs 49/36；4px OCR条数402；指标 {"node_precision": 0.245, "node_recall": 0.923, "edge_precision": 0.167, "edge_recall": 0.75, "edge_tp": 6, "edge_fp_false_connections": 30, "length_label_accuracy": 0.519, "ocr_label_accuracy": 0.773, "refusal_rate": 0.871}
- 组R骨架统计：{"removed_small_components": 164, "skeleton_px": 8036, "junction_clusters_raw": 62, "endpoints": 82, "arcs_raw": 92, "arcs_dropped_short": 189, "spur_arcs": 13, "blob_components_dropped": 135, "small_skeleton_components_dropped": 94, "text_erase_breaks": 56, "contracted_short_arcs": 35, "distance_merged_pairs": 68, "selfloop_arcs_dropped": 46, "isolated_loop_arcs_dropped": 0, "logical_junction_nodes": 22, "arcs_after_contract": 46}

### 10.6 待确认/未识别清单（节选，全量见参数表JSON）
- {"kind": "text_erase_break", "px": [2456, 18], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [2454, 52], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [2455, 86], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [349, 174], "dist_to_erase_px": 2.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [356, 182], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3094, 309], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [2971, 314], "dist_to_erase_px": 3.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3094, 318], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [2809, 380], "dist_to_erase_px": 12.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3033, 421], "dist_to_erase_px": 2.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3042, 432], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1133, 573], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1729, 590], "dist_to_erase_px": 2.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1121, 606], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1712, 607], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [622, 629], "dist_to_erase_px": 2.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1479, 630], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [351, 631], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [906, 631], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1320, 631], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3034, 631], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1126, 636], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [3039, 636], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1325, 638], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [357, 639], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [631, 639], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [912, 639], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1486, 639], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [905, 815], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [912, 824], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [349, 930], "dist_to_erase_px": 2.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [908, 937], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [357, 940], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [908, 952], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [910, 955], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [922, 955], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [1214, 1006], "dist_to_erase_px": 3.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [896, 1084], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [341, 1109], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}
- {"kind": "text_erase_break", "px": [341, 1126], "dist_to_erase_px": 1.0, "note": "文字擦除区附近骨架端点，可能为擦断路径，未桥接"}

- 编号绑定：N/IP标签绑上13个（首跑1/13）；段长度绑上0段（来源=标注），冲突8处进待确认。

### 10.7 已知局限（如实写）
- 真值坐标为看图估读，容差25单位；边对比只统计两端均匹配的可比边，段上点（IPS/C）切分口径未确认，边指标为保守估计。
- 长度绑定：合并段跨多条真值边时一段多字，按拒识规则记待确认不自动选；旋转数字（72/82/55/205/95/140）OCR未认出为整数，相关段长度未识别。长度认出率指标按OCR原文多重集计，与绑定分开。
- 双生节点：文字擦除断口在N23/IP23圈旁留下近距离端点节点，真值贪心匹配可能选错双生节点，造成个别边在指标上漏检而图面上段实际连在带标签节点上（见叠加图）。
- R5口径冲突：真值中N58/N7本身度数=2（圈在直线上），与R5“分支点度数>=3”不一致，校验报bad属口径问题非识别错误，待需求口径确认。
- IP83：C04与测量点⊙之间路径被“170”文字擦除擦断，⊙小圈被小连通域规则剔除，IP83标签绑到C04处节点，真值匹配超容差记漏检。
- 文字擦除会擦断穿过文字区的路径，断口记待确认未桥接，可能造成漏边。
- 符号团按填充率/分支密度整团剔除，团内不建节点；与线束相连的图标靠短弧收缩并入邻近节点。
- 遮罩误伤（IP76/IP80外形判表格）本轮未改zone，仍在；主干路径未被遮断靠叠加图核。
- 中文渲染为方框，中文功能名未识别（Q4）；长度单位标未确认（Q2）；独立验证区（R32）未跑，结论不外推全图。

### 10.8 来源链（R25）
- 源DXF哈希：f35038e02c828bbdc3609a95729f9ea548ba426c93a9863839f417c5dc8c6d21
- 8px渲染/OCR复用首跑产物（同图同参数）；4px组新渲染新OCR，OCR原始结果 qa/work_tileA/ocr_raw_4px.json。
- 叠加图：tileA_overlay2_full_20261202_025745.png、tileA_overlay2_zoom_N6_20261202_025745.png；骨架/擦除掩膜：qa/work_tileA/skeleton2_8px.png、erase_mask_8px.png
- 参数表：output/tileA_params2_20261202_025745.json/.xlsx
- 纯视觉审计：仅render_tile.py经visual_tracer/render.py碰DXF且只输出PNG+render.json；zone/trace2/ocr_tile/bind2/check/truth_eval不import ezdxf、不读DXF实体。

## 第三轮：隐藏文字渲染（分步S1~S7，2026-12-02 03:13，运行时间戳 20261202_031101）

真值未改。唯一变量：追踪输入改为渲染时跳过TEXT/MTEXT/ATTRIB的无字图，取消第二轮OCR框擦除；S2遮表在无字图新检，S5 OCR在新全图新跑；参数除config新增SKIP_TEXT_TYPES外未改。S6长度绑定沿用bind2（距离+字向候选+冲突拒识），逻辑说明7.2多特征评分未在本轮改，差异在此注明。

### 分步验收

| 步 | 结果 | 证据 |
|---|---|---|
| S1 | 过 | shape=(2400, 3200) fg_full=395514 fg_geom=198365 skipped_text=18610 compare=tileA_s1_dual_compare_20261202_031101.png |
| S2 | 过 | rects=12 risk_rects=7 overlay=tileA_mask_overlay3_20261202_031101.png IP76_in_mask=False IP80_in_mask=True |
| S3 | 过 | {'foreground_px': 66928, 'removed_small': 13, 'skeleton_px': 52060, 'junction_px': 6870, 'endpoints': 435} overlay=tileA_skeleton_overlay3_20261202_031101.png |
| S4 | 过 | logical_junctions=29 arcs=33 blobs_dropped=80 overlay=tileA_nodes_overlay3_20261202_031101.png mid=logical3_20261202_031101.json |
| S5 | 过 | ocr_items=503 file=ocr_3_20261202_031101.json |
| S6 | 过 | nodes=27 segs=23 labels_bound=14 length_bound=0 length_conflicts=7 pending=11 |
| S7 | 过 | old: nodeP=0.444 edgeTP=8 FP=15 | spec: nodeP=0.423 edgeTP=5 FP=18 refusal_node=0.385（走向判法修正后重算，见下） | tileA_params3_20261202_031101.json tileA_overlay3_full_20261202_031101.png |

### 五项指标（旧口径，与前两轮可比）

- 节点精确率 0.444 / 召回率 0.923（TP=12 FP=15 FN=1，机器节点27）
- 边精确率 0.348 / 召回率 1.000（TP=8 误连FP=15 FN=0，可比边=8，机器边=23，段23）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 0.840

### 五项指标（指标规范口径）

- 节点完整TP=11（位置匹配12，编号未识别0，类型不符1）P=0.423 R=0.846
- 边TP=5 FP=18 FN=3（端点对+走向；走错路3处：SEG006穿N58、SEG008穿N7、SEG009穿IP65）P=0.217 R=0.625
- 注：走向判法首算把段上点C01与边界点B_E_TRUNK也算“穿过其他真值节点”，属判法过严（段上点本就在路径上），已修正为只查branch/terminal关键节点并由保存实体重算（管线未重跑，参数表JSON已更新并注明）；修正前边TP=4/FP=19。
- 长度认出16/27，绑对0（可绑真值边8）；编号认出21/22，绑对18
- 拒识率(真值分母)：节点0.385 边1.000 长度1.000 编号0.182；机器侧待确认比例0.840
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）

### 错误清单（旧口径）
- 漏检真值节点：IP83
- 多检机器节点数：15；误连边数：15；漏检可比边：无
- 长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 校验与产物
- R4_two_ends：{"pass": true, "bad": []}
- R5_branch_degree：{"pass": false, "bad": ["ND012(N58,deg=2)", "ND016(N7,deg=2)"]}
- R6_no_self_loop：{"pass": true, "bad": []}
- R7_length_source：{"pass": true, "bad": []}
- R8_label_unique：{"pass": true, "duplicates": []}
- R19_dangling_ends：{"count": 12, "nodes": ["ND001", "ND002", "ND003", "ND004", "ND009", "ND013", "ND018", "ND020", "ND021", "ND022", "ND026", "ND027"]}
- R19_duplicate_edges：{"count": 0, "segs": []}
- R19_components：{"count": 4, "sizes": [21, 2, 2, 2]}
- R20_unlabeled_junctions：{"count": 3, "nodes": ["ND003", "ND010", "ND021"]}
- 叠加图：tileA_overlay3_full_20261202_031101.png、tileA_overlay3_zoom_N6_20261202_031101.png；参数表：output/tileA_params3_20261202_031101.json/.xlsx
- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；zone/trace3/ocr_tile/bind2/check/eval3不import ezdxf。

### 三轮对比（旧口径，同真值）

| 指标 | 首跑 | 第二轮 | 第三轮 |
|---|---|---|---|
| 节点数/段数 | 489/560 | 39/31 | 27/23 |
| 节点精确率/召回率 | 0.027/1.000 | 0.308/0.923 | 0.444/0.923 |
| 节点TP/FP/FN | 13/476/0 | 12/27/1 | 12/15/1 |
| 边精确率/召回率 | 0.000/0.000 | 0.194/0.750 | 0.348/1.000 |
| 边TP/误连FP/FN | 0/404/9 | 6/25/2 | 8/15/0 |
| 长度认出率 | 0.593 | 0.593 | 0.593 |
| 编号认出率 | 0.955 | 0.955 | 0.955 |
| 拒识率(旧口径) | 0.980 | 0.886 | 0.840 |
| 编号绑上 | 1/13 | 13个 | 14个 |
| 长度绑上 | 22段 | 0段 | 0段 |

### 第三轮残错与说明（如实写）

- IP83仍漏检：标签绑到C04卡扣处节点（ND017），C04→测量点⊙的斜线未被骨架跟住（叠加图上无橙点），⊙未成节点。原因不再是文字擦除（无字图无擦除），是该斜线与连接器外形团相连被符号团/小连通域规则吞掉，待下一轮针对连接器团内出线处理。
- 规范口径边TP=5（旧口径8）：3条端点对对但走向穿其他关键节点（SEG006穿N58、SEG008穿N7、SEG009穿IP65），链合并把相邻两段像素并进同一段所致，旧口径不查走向故记TP。
- 长度绑上仍0段：旋转数字8个未认出不变（OCR同图同引擎）；一段多字冲突7处拒识。长度业务口径Q11未确认前不自动选。
- 自动通过边0条：段状态须长度绑上才自动通过，本轮无段满足，双门槛安全量无样本（率记None），不冒充达标。
- S2回归：IP76真值点不在遮罩内，IP80真值点在遮罩内（外形仍被判表格，与第二轮同，测量点处节点ND011仍绑上IP80，主干未断靠叠加图核）。
- FP节点15个：接地符号团、擦除已取消故无断口端点，余为符号/箭头类（见叠加图）。
- R5仍报N58/N7度数2口径冲突（真值本身度数2），非识别错误。

## 第四轮：锚点先行（分步S1~S7+S4a，2026-12-02 03:43，运行时间戳 20261202_034147）

真值未改。唯一变量：S4前加S4a锚点检测（N小圆/⊙出线点/IPS黑方块），S4路径只认连接锚点/真分支点/边界端的弧，其余丢弃计数；S1/S2/S3/S5/S6/S7与第三轮一致；参数只在config新增ANCHOR_*一组。S6长度绑定沿用bind2（距离+字向候选+冲突拒识），逻辑说明7.2多特征评分未在本轮改，差异在此注明。

### 分步验收

| 步 | 结果 | 证据 |
|---|---|---|
| S1 | 过 | shape=(2400, 3200) fg_full=395514 fg_geom=198365 skipped_text=18610 compare=tileA_s1_dual_compare_20261202_034147.png |
| S2 | 过 | rects=12 risk_rects=7 overlay=tileA_mask_overlay4_20261202_034147.png IP76_in_mask=False IP80_in_mask=True |
| S3 | 过 | {'foreground_px': 66928, 'removed_small': 13, 'skeleton_px': 52060, 'junction_px': 6870, 'endpoints': 435} overlay=tileA_skeleton_overlay4_20261202_034147.png |
| S4a | 过 | anchors=30 (N=16 TERM=11 IPS=3 C1ignored=20) truth_coverage=0.923 missed=IP23 overlay=tileA_anchor_overlay4_20261202_034147.png |
| S4 | 过 | logical_junctions=29 arcs=25 (锚点过滤前32 丢7) snapped=20 splits=0 weak=3 overlay=tileA_nodes_overlay4_20261202_034147.png mid=logical4_20261202_034147.json |
| S5 | 过 | ocr_items=503 file=ocr_4_20261202_034147.json |
| S6 | 过 | nodes=21 segs=19 labels_bound=13 length_bound=0 length_conflicts=8 pending=13 |
| S7 | 过 | old: nodeP=0.619 edgeTP=9 FP=10 | spec: nodeP=0.600 edgeTP=5 FP=14 refusal_node=0.385 | tileA_params4_20261202_034147.json tileA_overlay4_full_20261202_034147.png |

### S4a锚点检出

- 锚点共30：N圆16、⊙出线点11、IPS方块3；C1圈忽略20
- 真值关键节点锚点覆盖率0.923（25单位内）；无锚点真值节点：IP23
- 锚点吸附逻辑节点20个（距离px：A002:17.2、A024:17.3、A001:17.5、A028:17.5、A027:30.0、A004:30.7、A030:31.2、A005:32.0、A029:98.2、A019:157.5、A003:182.9、A013:0.4、A012:2.6、A011:3.5、A006:4.2、A025:5.2、A016:6.2、A008:7.6、A026:13.6、A017:63.9）；未吸附N/TERM锚点：A014、A015、A018、A020、A021、A022、A023
- 弧过滤：过滤前32条，保留25，丢弃7（端点非锚点/分支/边界）；⊙切弧0处；弱端头兜底保留3个节点
- 锚点叠加图：tileA_anchor_overlay4_20261202_034147.png（蓝=N圆 红=⊙ 绿=IPS 黄十字=真值关键节点）

### 五项指标（旧口径，与前三轮可比）

- 节点精确率 0.619 / 召回率 1.000（TP=13 FP=8 FN=0，机器节点21）
- 边精确率 0.474 / 召回率 1.000（TP=9 误连FP=10 FN=0，可比边=9，机器边=19，段19）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 0.800

### 五项指标（指标规范口径）

- 节点完整TP=12（位置匹配13，编号未识别0，类型不符1）P=0.600 R=0.923
- 边TP=5 FP=14 FN=4（端点对+走向；走错路4处）P=0.263 R=0.556
- 长度认出16/27，绑对0（可绑真值边9）；编号认出21/22，绑对19
- 拒识率(真值分母)：节点0.385 边1.000 长度1.000 编号0.136；机器侧待确认比例0.800
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）

### 错误清单（旧口径）
- 漏检真值节点：无
- 多检机器节点数：8；误连边数：10；漏检可比边：无
- 长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 校验与产物
- R4_two_ends：{"pass": true, "bad": []}
- R5_branch_degree：{"pass": false, "bad": ["ND007(N58,deg=2)", "ND012(N7,deg=2)"]}
- R6_no_self_loop：{"pass": true, "bad": []}
- R7_length_source：{"pass": true, "bad": []}
- R8_label_unique：{"pass": true, "duplicates": []}
- R19_dangling_ends：{"count": 8, "nodes": ["ND001", "ND002", "ND010", "ND013", "ND015", "ND016", "ND020", "ND021"]}
- R19_duplicate_edges：{"count": 0, "segs": []}
- R19_components：{"count": 2, "sizes": [12, 9]}
- R20_unlabeled_junctions：{"count": 2, "nodes": ["ND013", "ND016"]}
- 叠加图：tileA_overlay4_full_20261202_034147.png、tileA_overlay4_zoom_N6_20261202_034147.png；参数表：output/tileA_params4_20261202_034147.json/.xlsx
- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；zone/anchors/trace3/trace4/ocr_tile/bind2/check/eval3不import ezdxf。

### 第四轮与第三轮对比（tileA，2026-12-02 03:43最终运行034147）

| 指标（旧口径） | 第三轮 | 第四轮 |
|---|---|---|
| 机器节点/段 | 27/23 | 21/19 |
| 节点 TP/FP/FN | 12/15/1 | 13/8/0 |
| 节点精确率/召回率 | 0.444/0.923 | 0.619/1.000 |
| 边 TP/误连FP/FN | 8/15/0 | 9/10/0 |
| 长度/编号认出率 | 0.593/0.955 | 0.593/0.955（不变） |
| 拒识率（旧口径） | 0.840 | 0.800 |

规范口径：节点完整TP 11→12（P 0.423→0.600），边TP 5→5、FP 18→14；走错路4处（N6-N7/N6-N58/N7-IP83链像素距N58真值点<25单位、N11-N12距IP65<25单位，属规范走向判法严格，非连错）。

IP83：**找回**。⊙锚点A019检出（距真值点13.6单位），吸附骨架端点后节点落在⊙中心，旧口径与规范口径均计TP；第三轮病灶“团内出线”靠锚点吸附绕过。IP23：⊙未检出（环被斜线打破、洞不闭合），靠弱端头兜底保留斜线段，旧口径节点计TP（端点位置容差内）、规范口径因编号未绑上计未完整。

还剩的假路径：主干上卡扣C01/C18圆被检为锚点并吸附出2个假节点（ND013/ND016，段被切开但仍是主干走向）；误连10条主要为主干被IPS/C切分口径差（真值按段上点切边、机器按锚点切边）与边界出框段，非连错对象。长度绑上仍为0（旋转数字未认出，本轮未改S5/S6）。

## 第五轮：代码整改（需求v4门控，分步S1~S7+S4a，2026-12-02 05:46，运行时间戳 20261202_054436）

真值未改。本轮按需求v4整改代码后重跑，口径与第四轮不同，**不可直接比**：第四轮指标是锚点参与拓扑的候选拓扑观察（一对多覆盖率旧口径）；本轮正式拓扑不用锚点、候选拓扑单独报，锚点改一对一分类指标，长度只出候选绑定。整改项：R43一对一锚点评价、R41正式/候选双拓扑、R42长度双状态、R33 Connector/Port/Edge三层字段、R44三层状态、R39依赖锁死。

### 分步三层状态

| 步 | 程序 | 人工 | 项目 | 证据 |
|---|---|---|---|---|
| S1 | 完成 | 未确认 | 未冻结门槛，不判达标 | shape=(2400, 3200) fg_full=395514 fg_geom=198365 skipped_text=18610 compare=tileA_s1_dual_compare5_20261202_054436.png |
| S2 | 完成 | 未确认 | 未冻结门槛，不判达标 | rects=12 risk_rects=7(人工未确认，正式拓扑门控) overlay=tileA_mask_overlay5_20261202_054436.png IP76_in_mask=False IP80_in_mask=True |
| S3 | 完成 | 未确认 | 未冻结门槛，不判达标 | {'foreground_px': 66928, 'removed_small': 13, 'skeleton_px': 52060, 'junction_px': 6870, 'endpoints': 435} overlay=tileA_skeleton_overlay5_20261202_054436.png |
| S4a | 完成 | 未确认 | 未冻结门槛，不判达标 | anchors=30 (N=16 TERM=11 IPS=3 C1ignored=20) 一对一: N P=0.5 R=1.0 | TERM P=0.364 R=0.8 | IPS P=1.0 R=1.0 | 检测覆盖率=0.938 拓扑可用率=0.0 overlay=tileA_anchor_overlay5_20261202_054436.png |
| S4 | 完成 | 未确认 | 未冻结门槛，不判达标 | 正式: 弧32(无锚点依赖) | 候选: 弧25(过滤前32 丢7) snapped=20 splits=0 weak=3 overlays=tileA_nodes_overlay5_formal_20261202_054436.png,tileA_nodes_overlay5_candidate_20261202_054436.png |
| S5 | 完成 | 未确认 | 未冻结门槛，不判达标 | ocr_items=503 file=ocr_5_20261202_054436.json |
| S6 | 完成 | 未确认 | 未冻结门槛，不判达标 | 正式: nodes=27 segs=23 conn=6 port=6 长度候选绑定=0 | 候选: nodes=21 segs=19 conn=5 port=5 长度候选绑定=0 |
| S7 | 完成 | 未确认 | 未冻结门槛，只报变化量，不判达标 | 正式 spec: nodeP=0.423 edgeTP=5 FP=18 | 候选 spec: nodeP=0.600 edgeTP=5 FP=14 | tileA_params5_20261202_054436.json tileA_overlay5_formal_full_20261202_054436.png |

### S4a候选锚点一对一分类指标（R43）

| 类 | TP | FP | FN | 精确率 | 召回率 | 真值数 | 候选数 |
|---|---|---|---|---|---|---|---|
| N | 8 | 8 | 0 | 0.5 | 1.0 | 8 | 16 |
| TERM | 4 | 7 | 1 | 0.364 | 0.8 | 5 | 11 |
| IPS | 3 | 0 | 0 | 1.0 | 1.0 | 3 | 3 |

- 检测覆盖率（一对一召回）0.938；拓扑可用率 0.0（已确认候选0个，语义未确认时为0属正常）
- 误检锚点：A003、A004、A005、A014、A015、A017、A018、A020、A021、A022、A023、A027、A028、A029、A030
- 重复检测：N6<-A008,A013；N58<-A013,A015,A014,A017,A012,A008；N7<-A012,A018,A013,A020,A015；IPS11<-A009,A010；IPS10<-A010,A009
- 类别判错：A003(TERM)->IPS11(IPS)；A005(TERM)->N6(N)；A023(N)->IP80(TERM)；A027(TERM)->N12(N)
- 并列冲突（待确认不配）：0处；漏检真值锚点：IP23
- 候选拓扑错误吸附8处、错误切段0处（独立清单见参数表JSON）
- 锚点叠加图：tileA_anchor_overlay5_20261202_054436.png（蓝=N圆 红=⊙ 绿=IPS 黄十字=真值关键节点）

### 正式拓扑指标（旧口径）

- 节点精确率 0.444 / 召回率 0.923（TP=12 FP=15 FN=1，机器节点27）
- 边精确率 0.348 / 召回率 1.000（TP=8 误连FP=15 FN=0，可比边=8，机器边=23，段23）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 0.840

### 正式拓扑指标（指标规范v2口径）

- 节点完整TP=11（位置匹配12，编号未识别0，类型不符1）P=0.423 R=0.846
- 边TP=5 FP=18 FN=3（端点对+走向；走错路3处）P=0.217 R=0.625
- 长度认出16/27，候选绑对0（可绑真值边8）；编号认出21/22，绑对18
- 拒识率(真值分母)：节点0.385 边1.000 长度1.000 编号0.182；机器侧待确认比例0.840
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）
- 漏检真值节点：IP23、IP83；长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 候选拓扑（未确认语义）指标（旧口径）

- 节点精确率 0.619 / 召回率 1.000（TP=13 FP=8 FN=0，机器节点21）
- 边精确率 0.474 / 召回率 1.000（TP=9 误连FP=10 FN=0，可比边=9，机器边=19，段19）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 1.000

### 候选拓扑（未确认语义）指标（指标规范v2口径）

- 节点完整TP=12（位置匹配13，编号未识别0，类型不符1）P=0.600 R=0.923
- 边TP=5 FP=14 FN=4（端点对+走向；走错路4处）P=0.263 R=0.556
- 长度认出16/27，候选绑对0（可绑真值边9）；编号认出21/22，绑对19
- 拒识率(真值分母)：节点1.000 边1.000 长度1.000 编号0.136；机器侧待确认比例1.000
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）
- 漏检真值节点：IP23；长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 三层模型与长度状态

- 正式拓扑：Connector 6个、Port 6个（位置依据待确认，关联边不标确定）；长度候选绑定0段，确定段长0段（Q11未确认，R42）。
- 候选拓扑：Connector 5个、Port 5个；长度候选绑定0段。
- 正式拓扑门控：风险区未逐项人工确认（R23/R44）+Q5/Q6/Q7语义未确认（R41）：正式拓扑仅作程序产物，未经人工工程确认，不得作正式交付。

### 校验与产物
- 正式校验：
  - R4_two_ends：{"pass": true, "bad": []}
  - R5_branch_degree：{"pass": false, "bad": ["ND012(N58,deg=2)", "ND016(N7,deg=2)"]}
  - R6_no_self_loop：{"pass": true, "bad": []}
  - R7_length_source：{"pass": true, "bad": []}
  - R8_label_unique：{"pass": true, "duplicates": []}
  - R19_dangling_ends：{"count": 12, "nodes": ["ND001", "ND002", "ND003", "ND004", "ND009", "ND013", "ND018", "ND020", "ND021", "ND022", "ND026", "ND027"]}
  - R19_duplicate_edges：{"count": 0, "segs": []}
  - R19_components：{"count": 4, "sizes": [21, 2, 2, 2]}
  - R20_unlabeled_junctions：{"count": 3, "nodes": ["ND003", "ND010", "ND021"]}
- 候选校验：
  - R4_two_ends：{"pass": true, "bad": []}
  - R5_branch_degree：{"pass": false, "bad": ["ND007(N58,deg=2)", "ND012(N7,deg=2)"]}
  - R6_no_self_loop：{"pass": true, "bad": []}
  - R7_length_source：{"pass": true, "bad": []}
  - R8_label_unique：{"pass": true, "duplicates": []}
  - R19_dangling_ends：{"count": 8, "nodes": ["ND001", "ND002", "ND010", "ND013", "ND015", "ND016", "ND020", "ND021"]}
  - R19_duplicate_edges：{"count": 0, "segs": []}
  - R19_components：{"count": 2, "sizes": [12, 9]}
  - R20_unlabeled_junctions：{"count": 2, "nodes": ["ND013", "ND016"]}
- 叠加图：正式 tileA_overlay5_formal_full_20261202_054436.png、tileA_overlay5_formal_zoom_N6_20261202_054436.png；候选 tileA_overlay5_candidate_full_20261202_054436.png、tileA_overlay5_candidate_zoom_N6_20261202_054436.png
- 参数表：output/tileA_params5_20261202_054436.json/.xlsx（正式+候选双拓扑）
- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；zone/anchors/trace3/trace4/ocr_tile/bind2/check/eval5不import ezdxf。

## 第六轮阶段1：渲染可靠性（GPT第五轮复审P0-1/P0-2/P0-3，2026-12-02 06:47 CST，验收运行时间戳 20261202_063211）

只改渲染（render3.py 重写 + config.py 字体规则 + run_render6.py 验收脚本），下游识别 S2~S7 本轮未跑；两块（tileA+val）已按新渲染重出三图与 render.json。

### P0-1 包围盒预过滤（旧：按插入点；新：按实体真实包围盒）

- 做法：全部实体用 ezdxf.bbox 真实包围盒与 tile bbox（含 margin 20）相交测试；算不出包围盒的保守保留并计数（两块各 6 个，render.json `prefilter.no_extents_kept`）。
- 与不裁剪整图同区域像素对照：tileA 差异 **0 像素**；val 差异 405 像素且最大差 1 灰阶（栅格化噪声，无实体丢失——丢实体不可能只有 1 灰阶差）。
- 新旧决策对比：旧逻辑会误丢、新逻辑救回 tileA 42 个（MTEXT 26/TEXT 7/LWPOLYLINE 9）、val 35 个（MTEXT 29/TEXT 2/LWPOLYLINE 4），多为插入点在框外、文字体跨界的文字（如 MTEXT 插入点 x=26367.6 在 tileA 左界外，包围盒右端 26380.8 已进 margin 区）；新逻辑丢弃而旧逻辑保留的 tileA 3155/val 3895 个经包围盒核查全部在框外（`lost_but_visible=0`），系旧逻辑 else 分支全图保留的 SPLINE/ELLIPSE/HATCH 等。
- 边界带新旧对照图（亲眼验，无可见差异）：qa/tileA_render6_boundary_20261202_063211.png、qa/val_render6_boundary_20261202_063211.png。

### P0-2 中文字体（旧：强制 DejaVu 全方框；新：样式映射+覆盖检查）

- 做法：运行时探测可用字体（不写死路径），按 STYLE 名/原字体名规则选字体，逐样式做 glyph coverage 检查，选首个全覆盖字体，无全覆盖时取缺字最少并记录；ezdxf 回退字体与 MTEXT 内嵌字体名同义词同步指向 CJK 回退字体。render.json `fonts` 节输出探测数、回退字体、79 个样式映射与逐样式缺字数。
- 结果：两块 `total_missing_glyphs=0`，回退字体 NotoSansCJK-Regular.ttc。
- 字体检查图（左旧 DejaVu 方框、右新字体，亲眼验中文全对）：qa/fontcheck6_titleblock_20261202_063211.png（标题栏：仪表线束/设计/校对/审核/工艺/T1Q 车型名）、qa/fontcheck6_funcname_20261202_063211.png（功能名：组合仪表/出线方向/电子助力转向 B）、qa/fontcheck6_technotes_20261202_063211.png（参考资料/更改记录：无线充电分支卡扣后移30mm）。

### P0-3 RGB 辅助通道

- 新增 `<prefix>_rgb_8px.png`（ColorPolicy.COLOR_SWAP_BW：彩色保留、ACI7 白底互换为黑），与全图/无字图同 bbox/分辨率/坐标；只作辅助特征，不写死图层语义。
- 渲染改源文档直渲（draw_entities）：旧 tmp 文档路线缺图层表曾致 RGB 全白，已弃用。副作用：BLACK 两图现按真实线型画虚线（约 240 个自定义线型实体），比旧版更忠实；下游未重跑，影响待下一轮识别时观察。
- 对齐验收：三图尺寸一致；RGB 墨迹与全图墨迹 IoU tileA 0.717/val 0.702（阈值不对称+彩色抗锯齿边所致，放大对照图亲眼验几何严丝合缝）：qa/tileA_render6_rgb_compare_20261202_063211.png、qa/val_render6_rgb_compare_20261202_063211.png。观察（不写死）：青=5contour 几何、绿=4dashed 表格、黑=1filament 文字，颜色种数 tileA 743/val 1106。

### OCR 认字率复测（新全图 vs 第五轮 ocr_5，同口径多重集）

| 块 | 编号认出率 | 长度认出率 | OCR 条数 | 含中文条数 |
|---|---|---|---|---|
| tileA 新 | 21/22 = 0.955 | 16/27 = 0.593 | 516 | 14 |
| tileA 旧 | 21/22 = 0.955 | 16/27 = 0.593 | 503 | 2 |
| val 新 | 30/35 = 0.857 | 15/32 = 0.469 | 467 | 31 |
| val 旧 | 30/35 = 0.857 | 15/32 = 0.469 | 450 | 4 |

编号/长度认出率不变（字体修复不改变数字与拉丁编号的渲染）；含中文条数 tileA 2→14、val 4→31——旧图中文是方框，OCR 基本认不出，新图中文可读（功能名/标题栏类文字后续版面分区与语义绑定可用）。OCR 明细：qa/work_tileA/ocr_6_20261202_063211.json、qa/work_val/ocr_6_20261202_063211.json；汇总 qa/render6_summary_20261202_063211.json。

### 三层状态（R44）

- 程序层：三项验收数字如上，render.json 字段齐（prefilter/fonts/output_rgb_png）。
- 人工层：助手已亲眼验字体检查图、边界带图、RGB 对照图；用户未看。
- 项目层：本轮只修渲染输入，算法可行性仍未证明；正式拓扑仍被 Q5~Q11 语义门控（可用率 0 不变）。

### 残留与下一步

- 阶段2：版面分区 layout.py（GPT P0-4），再对象先行受约束追踪（P0-5）。
- Q5~Q11 语义确认单仍等用户逐项拍板；Windows 干净环境未实测（字体探测按 Windows 系统字体族名设计，未在真 Windows 验证）。
- 本轮本地提交，未推送。

## 第六轮阶段2：版面分区 layout.py（GPT第五轮复审P0-4，2026-12-02 14:59 CST，运行时间戳 20261202_065905）

新增 `code/layout.py` + `code/run_layout6.py`，`code/zone.py` 改为只消费 layout.json（旧 detect_tables 废弃，调用直接报错指路），`run_steps5.py` 的 S2 改吃 layout 结果。分区只看像素（不读 DXF 图层/实体），真值未改，参数全在 config.py 新增 LAYOUT_* 一组。下游识别 S3~S7 本轮未重跑。

### 做法

- 整图概览渲染 1px/单位（bbox 25550,-60→30680,1150，5130×1210，全图+无字图）：本机跑 202.7 秒（全图 132.2s + 无字图 57.3s），未用 Kaggle。产物 qa/work_overview/（含 render_overview_1px.json 来源链）。
- 第一级整图分区：64px 分格算几何/文字笔画（全图−无字图差）/长横线/长竖线密度 + 横线行数。表格格须横密度≥0.08、竖密度≥0.006、横线行数≥4 三项同达标（2026-12-02 实测：大表/孔位小表竖密度 0.016~0.07，排板路径/主干/保险盒竖密度为 0——竖密度是关键区分项，单看横竖合计会被主干横线骗）。表格连通块按投影切分（分开贴连相邻表），再按"外围一格环排板格占比+面积上限"分大表/孔位小表；标题栏先按位置规则（贴内容右下界+高宽比例），长核检不出时短核（24px）右下角兜底；说明格（文字密几何疏）成技术要求区；排板格剔除已划入表/说明/标题的格后连通成排板区。
- 第二级 tile 内孔位小表（8px/单位）：网格块面积/横线行数/整行横线条数/矩形内文字密度四项判定。文字密度门槛 0.012（实测真表 0.018~0.119、连接器外形误检 0.0045~0.0084）；闭运算核 25→9（25 会把斜邻两表与连接器外形连成一片，tileA IP51/IP23 实测）。
- 风险区（R23）：表区内非网格墨迹、表区外扩 40px 带内疑似路径像素（≥60px 触发），逐个记录，状态=未确认。

### 分区结果（layout.json，qa/work_overview/layout.json + qa/layout_20261202_065905.json）

整图 26 区：大表区 3（Z004 中右 5 张大表合一框 589824 单位²、Z017/Z018 底部长表两段）、标题栏区 1（Z020）、技术要求区 2（Z021 主说明区 585728、Z022 右上小块）、排板区 4（Z023 主排板区 5058560，其余 3 为图框边/区间窄条）、概览级孔位小表 16。tile 级孔位小表：tileA 9、val 9。全图叠加图 qa/layout_overview_20261202_065905.png，两块放大 qa/tileA_layout_overlay_20261202_065905.png、qa/val_layout_overlay_20261202_065905.png（助手亲眼验：大表/说明/排板框位对，tile 内 Wire ID 表全框住，连接器外形未误框）。

### 真值落点核对（只读真值，逐个查）

| 块 | 真值节点落在排板区 | 真值段采样点全在排板区 | zone 遮罩遮住真值节点 |
|---|---|---|---|
| tileA | 27/27 | 25/25 | 0 |
| val | 41/41 | 36/36 | 0 |

段按端点直线采样 9 点查区（实际路径可能弯折，属近似核对）。中途曾有 3 个真值端头（IP80/IP58/IP59）落在误判的孔位小表框内，查明是连接器外形误检（文字密度 0.004~0.008），门槛改 0.012 后清零。

### 风险区清单（1 个，未确认）

- RISK001（tileA）：IP51 孔位表外扩 40px 带内疑似路径像素 262px，图纸坐标 [26624.9, 574.9 → 26729.0, 640.2]。带内含卡扣符号与 ":AMK12D-1M475-A" 文字，是否真路径贴表待人工看。按 R23，未确认前下游只许候选拓扑。
- 其余 17 个 tile 级表区：表内疑似路径像素 0~1px、外扩带最高 56px（<60 门槛），未触发风险记录（逻辑已逐个验数，不是没跑）。

### 三层状态（R44）

- 程序层：分区 44 区（整图 26 + tile 18）+ 风险 1，layout.json 字段齐（bbox 双坐标/类别/置信/依据特征），zone 消费验过（遮罩矩形 tileA 9/val 9，真值节点 0 被遮）。
- 人工层：助手已亲眼验整图+两块叠加图；用户未看；风险区 RISK001 未确认。
- 项目层：本轮只做分区输入，算法可行性仍未证明；正式拓扑仍被 Q5~Q11 语义门控（可用率 0 不变）。

### 已知局限

- 标题栏区 Z020 含配置表下部（两者贴连、共用图框底线，投影切分未分开）；远离排板区，不影响遮罩，类别标候选。
- 概览级孔位小表只检出 ≥8000 单位² 的 16 张；更小的孔位表靠 tile 级检测，整图其余区域的小表尚未全检（后续全图分块时补）。
- 底部长表被切成 Z017/Z018 两段大表 + Z016/Z019 两小块误标孔位小表（环测误判，仍被遮罩，类别待人工纠）。
- 5 张中右大表合为一个区 Z004（表间空隙 < 切分门槛）；遮罩用途无影响。
- val 顶边一张被 tile 边界切掉大半的表未检出（只剩底部几行，行数不够）。
- Windows 干净环境仍未实测。

### 残留与下一步

- 阶段3：对象先行受约束追踪（GPT P0-5）——先定位对象（N/⊙/IPS/C/连接器外形/孔位表），只在走线路廊内抽骨架。
- Q5~Q11 语义确认单仍等用户逐项拍板；RISK001 待人工确认。
- 本轮本地提交，未推送。

## 第六轮阶段3：对象先行受约束追踪（GPT第五轮复审P0-5，分步S1~S7+S4a，2026-12-02 07:11，运行时间戳 20261202_070855）

真值未改。新增 objects.py 先隔离对象（连接器外形/孔位小表/卡扣符号/⊙端口候选），骨架只在走廊（排板区-对象内部-表区）内算，锚点在走廊前景上检；骨架/锚点/绑定阈值一字未改。**输入已变**：S1为阶段1新渲染（真实虚线线型）、S2遮罩来自阶段2 layout分区，与第五轮对照只报变化量。v4门控不变：正式拓扑不用锚点、候选拓扑单独报，长度只出候选绑定。

### S2b对象隔离与走廊

- 对象207个：连接器外形8、连接器内部件120、孔位小表9（layout）、卡扣符号/符号团21、⊙端口候选11、路径类35、小碎片3；被遮对象158个。
- 走廊像素账：表区遮罩1387713px + 对象遮罩（外扩后）477089px + 非排板区0px → 走廊5815198px。真值节点被走廊遮住：IP80（只读核对，0为预期）。
- 对象叠加图：tileA_objects_overlay6_full_20261202_070855.png、tileA_objects_overlay6_zoom_N6_20261202_070855.png；对象表：qa/work_tileA/objects6_20261202_070855.json

### 分步三层状态

| 步 | 程序 | 人工 | 项目 | 证据 |
|---|---|---|---|---|
| S1 | 完成 | 未确认 | 未冻结门槛，不判达标 | shape=(2400, 3200) fg_full=392899 fg_geom=198471 skipped_text=18610 compare=tileA_s1_dual_compare5_20261202_070855.png |
| S2 | 完成 | 未确认 | 未冻结门槛，不判达标 | rects=9 risk_rects=1(人工未确认，正式拓扑门控) overlay=tileA_mask_overlay5_20261202_070855.png IP76_in_mask=False IP80_in_mask=False |
| S2b | 完成 | 未确认 | 未冻结门槛，不判达标 | objects=207 (连接器8 内部件120 孔位表9 符号21 端口候选11 路径类35 小碎片3) 走廊px=5815198 对象遮罩px=477089 非排板px=0 真值节点被遮=IP80 overlay=tileA_objects_overlay6_full_20261202_070855.png |
| S3 | 完成 | 未确认 | 未冻结门槛，不判达标 | {'foreground_px': 27239, 'removed_small': 8, 'skeleton_px': 21524, 'junction_px': 1246, 'endpoints': 47} overlay=tileA_skeleton_overlay5_20261202_070855.png |
| S4a | 完成 | 未确认 | 未冻结门槛，不判达标 | anchors=30 (N=16 TERM=11 IPS=3 C1ignored=20) 一对一: N P=0.5 R=1.0 | TERM P=0.455 R=1.0 | IPS P=1.0 R=1.0 | 检测覆盖率=1.0 拓扑可用率=0.0 overlay=tileA_anchor_overlay5_20261202_070855.png |
| S4 | 完成 | 未确认 | 未冻结门槛，不判达标 | 正式: 弧28(无锚点依赖) | 候选: 弧25(过滤前28 丢3) snapped=20 splits=0 weak=2 overlays=tileA_nodes_overlay5_formal_20261202_070855.png,tileA_nodes_overlay5_candidate_20261202_070855.png |
| S5 | 完成 | 未确认 | 未冻结门槛，不判达标 | ocr_items=516 file=ocr_5_20261202_070855.json |
| S6 | 完成 | 未确认 | 未冻结门槛，不判达标 | 正式: nodes=21 segs=19 conn=6 port=6 长度候选绑定=0 | 候选: nodes=21 segs=19 conn=6 port=6 长度候选绑定=0 |
| S7 | 完成 | 未确认 | 未冻结门槛，只报变化量，不判达标 | 正式 spec: nodeP=0.571 edgeTP=5 FP=14 | 候选 spec: nodeP=0.619 edgeTP=5 FP=14 | tileA_params6_20261202_070855.json tileA_overlay5_formal_full_20261202_070855.png |

### S4a候选锚点一对一分类指标（R43）

| 类 | TP | FP | FN | 精确率 | 召回率 | 真值数 | 候选数 |
|---|---|---|---|---|---|---|---|
| N | 8 | 8 | 0 | 0.5 | 1.0 | 8 | 16 |
| TERM | 5 | 6 | 0 | 0.455 | 1.0 | 5 | 11 |
| IPS | 3 | 0 | 0 | 1.0 | 1.0 | 3 | 3 |

- 检测覆盖率（一对一召回）1.0；拓扑可用率 0.0（已确认候选0个，语义未确认时为0属正常）
- 误检锚点：A003、A004、A005、A014、A015、A017、A018、A020、A021、A022、A023、A027、A028、A030
- 重复检测：N6<-A008,A013；N58<-A013,A015,A014,A017,A012,A008；N7<-A012,A018,A013,A020,A015；IPS11<-A009,A010；IPS10<-A010,A009
- 类别判错：A003(TERM)->IPS11(IPS)；A005(TERM)->N6(N)；A023(N)->IP80(TERM)；A027(TERM)->N12(N)
- 并列冲突（待确认不配）：0处；漏检真值锚点：无
- 候选拓扑错误吸附7处、错误切段0处（独立清单见参数表JSON）
- 锚点叠加图：tileA_anchor_overlay5_20261202_070855.png（蓝=N圆 红=⊙ 绿=IPS 黄十字=真值关键节点）

### 正式拓扑指标（旧口径）

- 节点精确率 0.571 / 召回率 0.923（TP=12 FP=9 FN=1，机器节点21）
- 边精确率 0.421 / 召回率 1.000（TP=8 误连FP=11 FN=0，可比边=8，机器边=19，段19）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 0.800

### 正式拓扑指标（指标规范v2口径）

- 节点完整TP=12（位置匹配12，编号未识别0，类型不符0）P=0.571 R=0.923
- 边TP=5 FP=14 FN=3（端点对+走向；走错路3处）P=0.263 R=0.625
- 长度认出16/27，候选绑对0（可绑真值边8）；编号认出21/22，绑对19
- 拒识率(真值分母)：节点0.385 边1.000 长度1.000 编号0.136；机器侧待确认比例0.800
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）
- 漏检真值节点：IP83；长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 候选拓扑（未确认语义）指标（旧口径）

- 节点精确率 0.619 / 召回率 1.000（TP=13 FP=8 FN=0，机器节点21）
- 边精确率 0.474 / 召回率 1.000（TP=9 误连FP=10 FN=0，可比边=9，机器边=19，段19）
- 长度认出率 0.593（16/27）；编号认出率 0.955（21/22）；拒识率(旧口径) 1.000

### 候选拓扑（未确认语义）指标（指标规范v2口径）

- 节点完整TP=13（位置匹配13，编号未识别0，类型不符0）P=0.619 R=1.000
- 边TP=5 FP=14 FN=4（端点对+走向；走错路4处）P=0.263 R=0.556
- 长度认出16/27，候选绑对0（可绑真值边9）；编号认出21/22，绑对20
- 拒识率(真值分母)：节点1.000 边1.000 长度1.000 编号0.091；机器侧待确认比例1.000
- 双门槛量：自动通过边0条其中误连0（率None），自动通过覆盖率0.000（门槛数值未冻结，只报量）
- 漏检真值节点：无；长度未认出：140、20、205、30、55、72、82、95；编号未认出：C01

### 三层模型与长度状态

- 正式拓扑：Connector 6个、Port 6个（位置依据待确认，关联边不标确定）；长度候选绑定0段，确定段长0段（Q11未确认，R42）。
- 候选拓扑：Connector 6个、Port 6个；长度候选绑定0段。
- 正式拓扑门控：风险区未逐项人工确认（R23/R44）+Q5/Q6/Q7语义未确认（R41）：正式拓扑仅作程序产物，未经人工工程确认，不得作正式交付。

### 校验与产物
- 正式校验：
  - R4_two_ends：{"pass": true, "bad": []}
  - R5_branch_degree：{"pass": false, "bad": ["ND008(N58,deg=2)", "ND012(N7,deg=2)"]}
  - R6_no_self_loop：{"pass": true, "bad": []}
  - R7_length_source：{"pass": true, "bad": []}
  - R8_label_unique：{"pass": true, "duplicates": []}
  - R19_dangling_ends：{"count": 7, "nodes": ["ND001", "ND002", "ND009", "ND015", "ND016", "ND020", "ND021"]}
  - R19_duplicate_edges：{"count": 0, "segs": []}
  - R19_components：{"count": 2, "sizes": [19, 2]}
  - R20_unlabeled_junctions：{"count": 1, "nodes": ["ND015"]}
- 候选校验：
  - R4_two_ends：{"pass": true, "bad": []}
  - R5_branch_degree：{"pass": false, "bad": ["ND007(N58,deg=2)", "ND012(N7,deg=2)"]}
  - R6_no_self_loop：{"pass": true, "bad": []}
  - R7_length_source：{"pass": true, "bad": []}
  - R8_label_unique：{"pass": true, "duplicates": []}
  - R19_dangling_ends：{"count": 7, "nodes": ["ND001", "ND002", "ND010", "ND013", "ND016", "ND020", "ND021"]}
  - R19_duplicate_edges：{"count": 0, "segs": []}
  - R19_components：{"count": 2, "sizes": [12, 9]}
  - R20_unlabeled_junctions：{"count": 2, "nodes": ["ND013", "ND016"]}
- 叠加图：正式 tileA_overlay5_formal_full_20261202_070855.png、tileA_overlay5_formal_zoom_N6_20261202_070855.png；候选 tileA_overlay5_candidate_full_20261202_070855.png、tileA_overlay5_candidate_zoom_N6_20261202_070855.png
- 参数表：output/tileA_params6_20261202_070855.json/.xlsx（正式+候选双拓扑）
- 纯视觉审计：仅render3.py碰DXF且只输出PNG+render.json；layout/zone/objects/anchors/trace3/trace4/ocr_tile/bind2/check/eval5不import ezdxf。

### 与第五轮同口径对照（tileA，输入已变：阶段1新渲染+阶段2 layout遮罩+阶段3走廊）

骨架层（S3，走廊内 vs 第五轮表区遮罩内）：前景 66928→27239px，骨架 52060→21524px，分支像素 6870→1246，端点 435→47。连接器内部线团与符号团在二值化前已被对象遮罩清零，不再进骨架（叠加图 tileA_skeleton_overlay5_20261202_070855.png 亲眼验：连接器/表内无骨架）。

锚点一对一（R43，第五轮→本轮）：

| 类 | TP | FP | FN | 精确率 | 召回率 |
|---|---|---|---|---|---|
| N | 8→8 | 8→8 | 0→0 | 0.500→0.500 | 1.000→1.000 |
| TERM | 4→5 | 7→6 | 1→0 | 0.364→0.455 | 0.800→1.000 |
| IPS | 3→3 | 0→0 | 0→0 | 1.000→1.000 | 1.000→1.000 |

检测覆盖率 0.938→1.000，拓扑可用率 0.000→0.000（Q5/Q6/Q7未确认，正常）。TERM 多找回 IP23（第五轮漏检）；IP80 的⊙圆环与连接器外形墨迹相连，靠端口保护盘保住（保护盘11个、实际解遮452px），仍为 TERM TP。表区前景上锚点候选62个，走廊上30个——对象内部假洞被走廊挡掉。

正式拓扑（无锚点依赖）：

| 口径 | 节点P | 节点R | 边TP | 误连FP | 边FN | 边P | 边R |
|---|---|---|---|---|---|---|---|
| 旧 | 0.444→0.571 | 0.923→0.923 | 8→8 | 15→11 | 0→0 | 0.348→0.421 | 1.000→1.000 |
| 规范v2 | 0.423→0.571 | 0.846→0.923 | 5→5 | 18→14 | 3→3 | 0.217→0.263 | 0.625→0.625 |

机器节点 27→21、段 23→19。规范口径多找回 IP23 节点；漏检只剩 IP83（正式拓扑节点落在 C04 大圆上、非⊙，候选拓扑靠锚点吸附落在⊙上为对）。拒识率（真值分母）节点 0.385→0.385、边 1.000→1.000、长度 1.000→1.000、编号 0.182→0.136。

候选拓扑（未确认语义）：旧口径节点P 0.619→0.619、边TP 9→9、误连 10→10；规范口径节点TP 12→13（P 0.600→0.619、R 0.923→1.000，漏检清零）、边TP 5→5、误连 14→14。候选拓扑本就靠锚点过滤，走廊增益主要体现在正式拓扑。

长度与编号：长度认出 16/27→16/27、绑对 0→0、候选绑定段 0→0；编号认出 21/22→21/22、绑对正式 18→19、候选 19→20。OCR 与绑定本轮未动，长度绑定仍为最弱项（旋转数字未认出、多候选拒识），待后续阶段（GPT P1-3）。

### 本轮结论与残留（tileA）

- 对象先行成立：正式拓扑误连（规范口径）18→14、旧口径 15→11，节点精确率两口径同升；骨架端点 435→47。未调任何骨架阈值，改的是追踪范围。
- 真值节点被走廊遮住 1 个：IP80——真值点 (26514,691) 落在连接器外形框内（Q6未确认的标注口径），⊙本身在走廊内且 TERM 检出为 TP，非路径误遮。路径像素被对象外扩咬掉 0px（路径像素保护生效，保护7px）。
- RISK001（IP51孔位表外扩带262px）仍未确认，正式拓扑仍只作程序产物（R23/R44）。
- 残留：IP65 引线箭头（细线）仍在走廊内，正式拓扑多一段假弧（ND015-ND016），候选拓扑已滤掉；C1 圈被简单弧救援判为路径类（骨架孤立环丢弃，无害，类别名不准）；个别大卡扣详图按面积命名为连接器外形（遮罩正确、名不准）。
- 三层状态：程序层九步全完成；人工层助手已亲眼验对象叠加图（全图+放大）、骨架图、正式/候选叠加图（全图+放大），用户未看；项目层门槛未冻结，只报变化量，算法可行性仍未证明，正式拓扑可用率仍0。



## 第六轮阶段4：长度绑定（GPT第五轮复审P1-3，旋转OCR+多特征打分，2026-12-02 07:56，运行时间戳 20261202_075222）

真值未改。上游复用阶段3产物（双拓扑/编号绑定/表矩形），只重跑旋转OCR与长度绑定；Q11未确认，长度确定值恒None，只出候选绑定（R42）。angle_deg改四点框长边重算（旧上边法对竖排字恒≈0，属旧病灶）。

### 分步三层状态

| 步 | 程序 | 人工 | 项目 | 证据 |
|---|---|---|---|---|
| S5b | 完成 | 未确认 | 未冻结门槛，不判达标 | angles=[-90.0, -60.0, -30.0, 30.0, 50.0, 90.0] items=732 file=ocr_7_20261202_075222.json dedupe_multi=485 dropped_same=874 dropped_diff=541 |
| S6b-formal | 完成 | 未确认 | 未冻结门槛，不判达标 | 候选绑定=12 冲突段=7 低置信待确认段=0 文字未绑=14 |
| S7-formal | 完成 | 未确认 | 未冻结门槛，只报变化量，不判达标 | spec: len_hit=27/27 len_bound=4 nodeP=0.571 edgeTP=5 FP=14 overlay=tileA_len_overlay7_formal_full_20261202_075222.png |
| S6b-candidate | 完成 | 未确认 | 未冻结门槛，不判达标 | 候选绑定=11 冲突段=8 低置信待确认段=0 文字未绑=16 |
| S7-candidate | 完成 | 未确认 | 未冻结门槛，只报变化量，不判达标 | spec: len_hit=27/27 len_bound=4 nodeP=0.619 edgeTP=5 FP=14 overlay=tileA_len_overlay7_candidate_full_20261202_075222.png |

### 旋转OCR

- 旋转角 [-90.0, -60.0, -30.0, 30.0, 50.0, 90.0]（段方向分箱+±90）；各角条目数 {'0': 516, '-90': 343, '-60': 252, '-30': 233, '30': 229, '50': 242, '90': 332}；合并后 732 条。
- 去重：多条同组 485 组，同文本舍弃 874 条，异文本舍弃 541 条（清单见参数表 stage4_ocr.dropped_diff_text）。

### 正式拓扑长度结果

- 认出率：旧口径 1.000（27/27）；规范口径 27/27
- 候选绑定段 12；候选绑对 4（可绑真值边 8）；冲突段 7；低置信待确认段 0
- 文字未绑 14 条（原因分布见参数表 length_bind_stats.texts_rejected）
- 长度未认出：无
- 节点/边（应与阶段3一致）：节点P 0.571 R 0.923；边TP 5 FP 14

### 候选拓扑（未确认语义）长度结果

- 认出率：旧口径 1.000（27/27）；规范口径 27/27
- 候选绑定段 11；候选绑对 4（可绑真值边 9）；冲突段 8；低置信待确认段 0
- 文字未绑 16 条（原因分布见参数表 length_bind_stats.texts_rejected）
- 长度未认出：无
- 节点/边（应与阶段3一致）：节点P 0.619 R 1.000；边TP 5 FP 14

### 产物

- 参数表：output/tileA_params7_20261202_075222.json/.xlsx；OCR合并结果：qa/work_tileA/ocr_7_20261202_075222.json
- 长度叠加图：正式 tileA_len_overlay7_formal_full_20261202_075222.png / tileA_len_overlay7_formal_zoom_N6_20261202_075222.png；候选 tileA_len_overlay7_candidate_full_20261202_075222.png / tileA_len_overlay7_candidate_zoom_N6_20261202_075222.png（绿框=候选绑定 红框=冲突 灰框=未绑 品红线=绑定线）
- 纯视觉审计：旋转OCR与绑定只吃PNG像素与阶段3段表，不读DXF。

## 整图分块识别（2026-12-02，用户17:37指示：先分割成图片块再逐块识别提取，提取结果与原图对比；17:43定分块优先并同步五份文档）

### 做法

- 分块：以 layout 主排板区 Z023（25550,-66 → 29710,1150）为范围切规则网格，块 400×300 单位、重叠 60 单位、步长 340×240、末块回退对齐（参数在 config TILE_*，需求 R46）。共 5 行×13 列=**65 块**，块号 `T_r<行>_c<列>`。每块三图（全图/无字图/RGB，8px/单位，复用 render3）存 `qa/tiles/<块号>/`，清单 `qa/tiles/manifest.json`（块号/行列/bbox/邻居/三图路径/分区交叠/墨迹率/状态，逐块落盘可续跑）。65 块全部渲染完成（本机约 38 秒/块，未用 Kaggle）。
- 逐块识别：每块跑现有全链（layout 遮表→对象隔离→走廊骨架→候选锚点→正式/候选双拓扑→OCR 旋转复认→bind3 长度打分绑定→check），新入口 `code/run_tiling.py`，产物按块存（params.json 与 params7 同模型、stats.json、对比图）。无冻结真值的块不跑真值指标、不称验证。门控不变：候选锚点不进正式拓扑（R41）、长度只出候选绑定（R42）、风险区未确认正式拓扑只作程序产物（R23）。
- 对比：每块对比图（原图底+段橙/节点蓝圈/长度框绿=候选绑定红=冲突灰=未绑/品红绑定线，正式与候选各一张）；整图总览拼贴 `qa/tiles/overview_compare.png`（1px/单位，网格+块号+状态）；汇总 `qa/tiles/summary.csv` + `summary.json`。
- 跨块重复：相邻块正式拓扑节点图纸坐标距离≤25 单位（config TILE_DUP_TOL_UNITS）配对，只标注不合并（R48）。

### 本轮实际跑了几块（实话）

**65 块全部渲染，识别完成 12 块，还剩 53 块未识别**（状态在 manifest/summary 逐块列明，不把部分说成全部）。已识别为连续片区 c02~c04 × r00~r03（覆盖 tileA/val 及其上下邻块，单块识别约 2~9 分钟，慢在旋转 OCR）。未识别 53 块中含 1 块真空块（T_r03_c07 墨迹率 0.0000）、8 块大表主导块（r01/r02 行 c09~c12，非排板占比≥0.84，识别价值低但仍未跑，不算已处理）。

### 已识别 12 块统计（正式拓扑；候选拓扑见各块 stats.json）

| 块 | 锚点 | 节点 | 段 | 长度候选绑 | 长度冲突段 | 待确认 | 耗时s |
|---|---|---|---|---|---|---|---|
| T_r00_c02 | 0 | 15 | 25 | 0 | 1 | 4 | 171.5 |
| T_r00_c03 | 0 | 0 | 0 | 0 | 0 | 3 | 124.3 |
| T_r00_c04 | 0 | 0 | 0 | 0 | 0 | 2 | 119.3 |
| T_r01_c02 | 29 | 16 | 14 | 5 | 5 | 7 | 233.4 |
| T_r01_c03 | 19 | 18 | 14 | 9 | 4 | 7 | 382.5 |
| T_r01_c04 | 20 | 16 | 14 | 4 | 7 | 9 | 452.4 |
| T_r02_c02 | 13 | 21 | 15 | 7 | 2 | 4 | 114.9 |
| T_r02_c03 | 19 | 21 | 17 | 6 | 5 | 15 | 354.2 |
| T_r02_c04 | 33 | 30 | 25 | 13 | 7 | 16 | 542.0 |
| T_r03_c02 | 14 | 23 | 22 | 10 | 2 | 4 | 119.7 |
| T_r03_c03 | 20 | 36 | 36 | 8 | 7 | 11 | 460.1 |
| T_r03_c04 | 19 | 27 | 23 | 7 | 4 | 10 | 435.2 |
| 合计（未去重，含跨块重复候选） | 186 | 223 | 205 | 69 | 44 | 92 | — |

- T_r00_c03/c04 节点 0 不是故障：亲眼验原图，该两块全是孔位表（IP167/IP168/IP65 表），无排板路径，锚点 0、节点 0 属正确结果。
- T_r00_c02 锚点 0 但有节点 15/段 25：该块上半为表、下沿有路径，骨架节点在但无 N 圆/⊙/IPS 符号被检出，长度候选绑 0（段多为表区边缘碎段，待人工看，不硬绑属正确拒识方向）。

### 跨块重复候选

已识别 12 块相邻配对共 **131 对**（多对多配对，非 131 个唯一对象；明细在 summary.json）。其中有真重复（同节点在重叠区两块都检出），也有邻近不同对象被配上（25 单位容差内多个节点时一对多）。发现一类真问题：同一物理节点在相邻块绑了不同编号（如坐标 26612.6,665.4 处 T_r01_c02 绑 N4、T_r01_c03 绑 N11，距离 4.6 单位）——跨块编号一致性须等合并规则时一并定，本轮只标注不合并、不改任一块结果。

### 对比图亲眼验

总览拼贴全图 + 抽块放大验过：T_r01_c03（主干段贴合、N11/N73/N71 节点落在真点、绿绑对 70/10/65 等、红冲突可见）、T_r03_c03（N14/N16/N17/N39/N50 主干与接地分支、IPS14、绿绑 100/65/90 等）、T_r00_c03 原图（全表无路径，零节点属实）。中文渲染可读（短路器/护套型号等）。

### 文档更新清单（17:43 补充要求，方案改分块优先、五份文档同一条链）

- `docs/工程技术需求.md`：升 v5，新增 5.1 节 R46（分块规则）/R47（逐块产物与对比）/R48（跨块重复只标注不合并），第 1 节加处理方式，第 10 节加 v5 对照行；其余 R 条与 Q 项未动。
- `docs/实现方案描述.md`：升 v5，总流程改分块优先链，模块表换现行模块（render3/layout/zone/objects/trace4/anchors/ocr_rot/bind3/run_tiling），旧两块试点降为第 4 节历史说明，字体/分区/对象先行/长度绑定按第六轮实况更新。
- `docs/实现逻辑说明.md`：升 v5，逻辑链改整图渲染→layout 分区→分块→逐块链→对比→跨块标注→汇总，补块内像素↔图纸坐标换算、块边处理、重叠区去重口径，数值与 config 一致。
- `docs/分步实施计划.md`：升 v5，步骤改 S1 整图渲染→S2 分区→S3 分块→S4 逐块识别→S5 对比→S6 汇总，每步验收对应改，旧 S1~S7 降为历史记录。
- `docs/需求说明.md`：摘要改 v5 口径（分块优先处理方式、状态更新）。
- 自查：五份文档流程同一条链；块 400×300/重叠 60/容差 25/8px 与 config 一致；无旧流程（render_tile/detect_tables/强制 DejaVu）残留为现行写法（仅历史/废弃注记）。

### 还剩什么

1. 53 块未识别（清单在 summary.csv；按单块 2~9 分钟估算全跑约 4~6 小时，可续跑 `run_tiling.py recognize`，或发 Kaggle 并行）。
2. 跨块合并规则待用户定（留哪块/编号冲突怎么裁/计数口径），定之前汇总计数含重复候选、未去重。
3. Q5~Q11 语义与 RISK001 仍未确认：正式拓扑可用率仍 0，长度确定值仍 0 条。
4. Windows 干净环境未实测（同前）。
5. 环境备注：沙箱重启后 `.pylibs/contextvars.py` 垫片缺 `__class_getitem__` 导致 scipy/skimage 导入失败，已补垫片（环境修复，非项目代码，Windows 正常环境不受影响）。
