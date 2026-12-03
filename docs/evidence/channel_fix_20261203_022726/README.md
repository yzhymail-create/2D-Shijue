# 证据图：channel_fix 20261203_022726（tileA，GPT 第三轮整改后复跑）

- 运行编号：`channel_fix_20261203_022726`（JSON：`qa/work_tileA/channel_fix_20261203_022726.json`，已入仓）
- 代码版本：JSON 内 `code_version` 字段（git 短哈希）+ `config_snapshot`
- 解码：`PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py`（b64→PNG 并校验 sha256）

| 文件 | 对应 JSON `overlays` 字段 | sha256 |
|---|---|---|
| tileA_channel_fix_channel_overlay_20261203_022726.png | channel | ba3929f0d5b159a0f017445d20169db6c9f1a347ac944d8577c1df31749051b6 |
| tileA_channel_fix_channel_overlay_zoom_CZ34_20261203_022726.png | channel_zoom_CZ34 | 971d2ab97c41ee4c674d42d09c9a0cbb439071bcb79d933915e18285d7bcfda7 |

内容：补线前骨架蓝+最终骨架红+补线绿（沿实际路径折线）+交点标记。本轮 tileA 四对均为 chord 模式（实测垂距 1.0-1.68px），与 000116 结果一致（通道图 sha256 与 000116 相同）。

> 注（自家审查 Y-1，2026-12-03）：本运行为未对齐运行——运行时整改代码未提交，JSON `code_version` 记父提交 5edbaaf，非实际运行代码。对齐重跑为 20261203_023554（code_version=d86f608），结果逐项一致；本运行保留不删，不作代码身份证据。
