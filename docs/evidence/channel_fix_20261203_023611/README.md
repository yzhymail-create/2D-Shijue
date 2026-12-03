# 证据图：channel_fix 20261203_023611（val，code_version 对齐重跑）

- 运行编号：`channel_fix_20261203_023611`（JSON：`qa/work_val/channel_fix_20261203_023611.json`，已入仓）
- 代码版本：JSON 内 `code_version=d86f608`（提交后重跑，代码身份对齐；自家审查 Y-1）
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并自动校验 README 哈希）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| val_channel_fix_channel_overlay_20261203_023611.png | channel | 1f6185d7b495f705c90e6decd74c96c9072ba3c79b45a6db2ff60099bf08ddbc |
| val_channel_fix_channel_overlay_zoom_CZ34_20261203_023611.png | channel_zoom_CZ34 | bfcadbb3114d8d4daf9a1f6f851ce6b6b247a9093e7da90d34209b8a12a9cb13 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。结果与未对齐运行（022726/022742/022801）逐项一致，仅 code_version 对齐实际运行代码。
