# 证据图：channel_fix 20261203_023554（tileA，code_version 对齐重跑）

- 运行编号：`channel_fix_20261203_023554`（JSON：`qa/work_tileA/channel_fix_20261203_023554.json`，已入仓）
- 代码版本：JSON 内 `code_version=d86f608`（提交后重跑，代码身份对齐；自家审查 Y-1）
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并自动校验 README 哈希）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| tileA_channel_fix_channel_overlay_20261203_023554.png | channel | ba3929f0d5b159a0f017445d20169db6c9f1a347ac944d8577c1df31749051b6 |
| tileA_channel_fix_channel_overlay_zoom_CZ34_20261203_023554.png | channel_zoom_CZ34 | 971d2ab97c41ee4c674d42d09c9a0cbb439071bcb79d933915e18285d7bcfda7 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。结果与未对齐运行（022726/022742/022801）逐项一致，仅 code_version 对齐实际运行代码。
