# 冲突证据卡（GPT 第十三轮复审任务 B）

生成：`code/make_conflict_evidence_cards.py`（参数只在 `code/config.py` 的
`CONFLICT_EVIDENCE_*` 区）。来源：`qa/stitch_pilot/stitch_result_65tiles.json`
（SHA256 见各 JSON 的 `source.stitch_result_sha256`）+ 各块 work JSON
（BX 坐标/切线/重叠带）+ 各块渲染图 `qa/tiles/<tile>/<tile>_full_8px.png`。
本卡只呈现证据，不自动选胜者；状态以 stitch_result 为准。

> 更正（2026-12-12，GPT 第十四轮补充核验 §1）：本 README 与 v1 生成脚本
> 自查所称“22 组每组 PNG+JSON 齐全”只证明生成运行时的产物，不证明
> 当前 Git 提交包含全部 PNG。实测远程入仓：JSON 22/22，PNG base64
> 17/22（CG001–CG017；CG018–CG022 缺图，本地 PNG 齐全、可解码，
> SHA256 见 v2 目录 `manifest.json`，PNG 可由生成脚本复现）。
> v2（`conflict_evidence_cards_20261212/`）已修证据字段口径并新增③焦点放大图。

## 画法

- 窗口：每组全部附着点 / BX 点 / 虚拟投影点的包围盒，外扩
  `CONFLICT_EVIDENCE_CONTEXT_UNITS` = 60 图纸单位/侧（8px/单位下 = 480px/侧，
  高于 GPT 要求的边界两侧各 40–80px）；裁剪图按面板宽度等比显示，实测倍率
  见各 JSON 的 `window_note`（随窗口大小而变，非固定值；旧 `CONFLICT_EVIDENCE_UPSCALE`
  = 2x 文案失实，已于 2026-12-10 删除该常量并改写文案）。
- ① 局部裁剪：每个相关块一张，窗口∩块框；蓝框=块框，橙色虚线=与相关块的重叠区
  （取 work JSON `boundary_continuation.overlap_bands`），比例尺 10 图纸单位。
- ② 示意图：同一窗口的矢量式叠加——全部候选全局弧折线（彩色，端点画圈）、
  BX（橙色菱形 ◆ + 短 ID）、虚拟投影点（紫色 ✕ + `VP:<CE>`）、附着点（绿色圆圈）、
  CE 方向箭头（颜色与 CE 一一对应；两端重合 dist≈0 时沿 BX 切线画一段短箭，
  只表示方向，不代表位移）、块框、重叠区（淡黄）、20 单位坐标网格。
- 坐标系：图纸坐标，x 向右、y 向上；块渲染图按 `px=(x-x1)*8, py=(y2-y)*8` 换算
  （每块 bbox 取自 stitch_result 的 tiles 表，不读全局默认值）。

## JSON 字段（与图同名，`<CGxxx>_evidence.json`）

- `window_drawing` / `focus_points_drawing`：窗口与焦点坐标；`tiles`：相关块 bbox、
  渲染图路径、与相关块的重叠带；`bx_list`：BX 全 ID、坐标、切线、所在块。
- `continuation_edges[]`（逐条 CE）：`dist_units`、`bx_tangent_diff_deg`、
  `arc_tangent_diff_deg`、两端到 BX 距离、`curve_overlap`（两侧重叠长度/区间/
  歧义标志 + 匹配的 `arc_overlap_relations`：relation、cover_frac、并集长度、
  方向对应）、`evidence_completeness`、`missing_fields`（排名缺失 + 本卡补算：
  bx_b 缺失 / supporting 为空 / 无重叠关系 / 切线缺失）、`supporting_sources`、
  `duplicate_observation_relations`（与其他 CE 共享局部弧观测或 BX 的关系）。
- `manual_truth`：人工真值，默认 `verdict="未标注"`，选项：合法连接 / 同一多分支节点 /
  重复观测 / 错误连接 / 无法判断；标注时填 `annotator` / `annotated_at` / `confidence` / `note`。
- `marker_check`：图中 BX 标注是否找到坐标的核对清单；找不到的 BX 在 JSON 里
  `found_in_tile_work_json=false`、图上无菱形，须先查 work JSON 再裁决。

## 自查

脚本跑完自动核对：22 组每组 PNG+JSON 齐全、PNG 可打开、JSON 可解析、
`manual_truth.verdict` 初始均为“未标注”、JSON 的 CE 清单与 stitch_result 的
`continuation_ids` 一致。抽查方法：打开 PNG 看字是否溢出、线是否落在正确位置、
ID 是否与 JSON / stitch_result 的 audit 一致。
