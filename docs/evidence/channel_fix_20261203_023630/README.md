# 证据图：channel_fix 20261203_023630（T_r04_c01，code_version 对齐重跑）

- 运行编号：`channel_fix_20261203_023630`（JSON：`qa/work_T_r04_c01/channel_fix_20261203_023630.json`，已入仓）
- 代码版本：JSON 内 `code_version=d86f608`（提交后重跑，代码身份对齐；自家审查 Y-1）
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并自动校验 README 哈希）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| T_r04_c01_channel_fix_channel_overlay_20261203_023630.png | channel | 3340c158f37f227750a51cceb24bb00987699bf2a538dfbc8a97573c090cbb20 |
| T_r04_c01_channel_fix_channel_overlay_zoom_CZ34_20261203_023630.png | channel_zoom_CZ34 | 31811e8ffda8bae9d85dbb1e0772a6a04f90d67b2a5ddfa6687e84fdc63c09e3 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。结果与未对齐运行（022726/022742/022801）逐项一致，仅 code_version 对齐实际运行代码。
