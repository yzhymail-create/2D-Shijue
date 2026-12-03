# 证据图：channel_fix 20261203_022742（val，GPT 第三轮整改后复跑）

- 运行编号：`channel_fix_20261203_022742`（JSON：`qa/work_val/channel_fix_20261203_022742.json`，已入仓）
- 代码版本：JSON 内 `code_version` 字段（git 短哈希）+ `config_snapshot`
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并校验 sha256）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| val_channel_fix_channel_overlay_20261203_022742.png | channel | 1f6185d7b495f705c90e6decd74c96c9072ba3c79b45a6db2ff60099bf08ddbc |
| val_channel_fix_channel_overlay_zoom_CZ34_20261203_022742.png | channel_zoom_CZ34 | bfcadbb3114d8d4daf9a1f6f851ce6b6b247a9093e7da90d34209b8a12a9cb13 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。CZ05 为 path 模式（垂距 5.0px 沿路径画）；CZ03/CZ04 多路线并列待确认（黄叉），未补线。

> 注（自家审查 Y-1，2026-12-03）：本运行为未对齐运行——运行时整改代码未提交，JSON `code_version` 记父提交 5edbaaf，非实际运行代码。对齐重跑为 20261203_023611（code_version=d86f608），结果逐项一致；本运行保留不删，不作代码身份证据。
