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
