# 证据图：channel_fix 20261203_022801（T_r04_c01，GPT 第三轮整改后复跑）

- 运行编号：`channel_fix_20261203_022801`（JSON：`qa/work_T_r04_c01/channel_fix_20261203_022801.json`，已入仓）
- 代码版本：JSON 内 `code_version` 字段（git 短哈希）+ `config_snapshot`
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并校验 sha256）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| T_r04_c01_channel_fix_channel_overlay_20261203_022801.png | channel | 3340c158f37f227750a51cceb24bb00987699bf2a538dfbc8a97573c090cbb20 |
| T_r04_c01_channel_fix_channel_overlay_zoom_CZ34_20261203_022801.png | channel_zoom_CZ34 | 31811e8ffda8bae9d85dbb1e0772a6a04f90d67b2a5ddfa6687e84fdc63c09e3 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。CZ02 为 path 模式（垂距 4.0px 沿路径画）。

> 注（自家审查 Y-1，2026-12-03）：本运行为未对齐运行——运行时整改代码未提交，JSON `code_version` 记父提交 5edbaaf，非实际运行代码。对齐重跑为 20261203_023630（code_version=d86f608），结果逐项一致；本运行保留不删，不作代码身份证据。
