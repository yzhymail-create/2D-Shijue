# 冲突证据卡（GPT 第十三轮复审任务 B）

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
  = 10 图纸单位（边长不足 `FOCUS_MIN_SPAN_UNITS` =
  20 单位时补到该值），
  与②同一画法、高度封顶 `FOCUS_MAX_HEIGHT_PX` = 1400px；实测放大倍率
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
