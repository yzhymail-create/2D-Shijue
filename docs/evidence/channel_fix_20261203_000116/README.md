# 证据图：channel_fix 20261203_000116

- 运行编号：`channel_fix_20261203_000116`（JSON：`qa/work_tileA/channel_fix_20261203_000116.json`，已入仓）
- 代码提交：`a15ddf7`（通道恢复整改审查整改后的代码；本轮 GPT v2 整改代码另见提交历史）
- 入仓原因：GPT v2 §6/§7 要求关键 PNG 与 JSON 同运行编号入仓供外部复核（qa/*.png 默认忽略，本目录为例外复制）

| 文件 | 对应 JSON `overlays` 字段 | 内容 |
|---|---|---|
| tileA_channel_fix_mask_overlay_20261203_000116.png | mask | 原图+卡扣区掩膜半透明+区号 |
| tileA_channel_fix_channel_overlay_20261203_000116.png | channel | 最终骨架红+补线绿粗+交点清单标记 |
| tileA_channel_fix_channel_overlay_zoom_CZ34_20261203_000116.png | channel_zoom_CZ34 | CZ03/CZ04 放大（路径经眼圈连续） |
| tileA_channel_fix_node_overlay_20261203_000116.png | node | 节点候选蓝+穿越点品红 |
| tileA_practice2_geometry_overlay_20261202_140519.png | （练习2 运行 140519，非 000116） | 练习2 节点候选图，随附对照，运行编号不同勿混用 |

注：235710 为审查前一轮运行，其图不在本目录；报告只引 000116。

## 解码与校验（GPT 第三轮 P1-3，2026-12-03 补）

远程仓只有 `.png.b64.txt`（push-files 不收二进制）。一键还原并校验：

```
PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py
```

各图 sha256（解码后 PNG 字节）：

| 文件 | sha256 |
|---|---|
| tileA_channel_fix_channel_overlay_20261203_000116.png | ba3929f0d5b159a0f017445d20169db6c9f1a347ac944d8577c1df31749051b6 |
| tileA_channel_fix_channel_overlay_zoom_CZ34_20261203_000116.png | 971d2ab97c41ee4c674d42d09c9a0cbb439071bcb79d933915e18285d7bcfda7 |
| tileA_channel_fix_mask_overlay_20261203_000116.png | 4118f94592bb7472eaab790a51ff5f55691a08082daf1fc8d9ce8a8a44a76112 |
| tileA_channel_fix_node_overlay_20261203_000116.png | e84d4381a46c47bec79a423eb0cf3353046008a2577dc12586b61cc856e3ebe9 |
| tileA_practice2_geometry_overlay_20261202_140519.png | 97c3b33d1407b849ca2426b9003392551d7ec916398024917669f73e0e8c1012 |

表述纪律：本目录只证明"图已入仓"，不等于"图像已人工复核"（复核记录见各实验报告）。
