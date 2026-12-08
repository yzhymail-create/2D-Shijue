# 问题图解码说明（供 GPT / Gimi 下轮审查自助解码）

基线：远程 main 4fb588e4（第十二轮处置后）；拼接结果 qa/stitch_pilot/stitch_result_65tiles.json；验收 v6 acceptance_metrics_20261207_232726.json。

## 1. 为什么是 base64

推仓工具（github push-files）只收 UTF-8 文本，PNG 二进制推不上去。所以每张图转成了同名 `.b64.txt`：标准 base64，一行到底、无换行、无头、无 data: 前缀，文件名即原 PNG 文件名 + `.b64.txt`。

## 2. 怎么解码

首选仓库脚本（自动校验 PNG 魔数与 sha256 表）：

```
PYTHONPATH=/home/hatch/workspace/.pylibs python3 code/decode_evidence.py
```

没有脚本也能解（任选其一）：

```
base64 -d <图>.png.b64.txt > <图>.png        # Linux
python3 -c "import base64,sys; open('<图>.png','wb').write(base64.b64decode(open('<图>.png.b64.txt').read()))"
```

## 3. 每张图一张表

| 块 | 文件名 | 对应问题点 | 图上哪 | 代码里哪 | 为什么定不下来 | 需要什么建议 |
|---|---|---|---|---|---|---|
| T_r04_c01 | T_r04_c01_full_8px.png | CG001：GA096 被 2 条接续认领 | (26024.0, 233.875) / 图上像素 (1072, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG002：GA096 被 2 条接续认领 | (26074.5, 233.875) / 图上像素 (1476, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG003：GA100 被 2 条接续认领 | (26025.625, 233.875) / 图上像素 (1085, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG004：GA100 被 2 条接续认领 | (26073.375, 233.875) / 图上像素 (1467, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG014：GA097 被 2 条接续认领 | (26074.5, 233.875) / 图上像素 (1476, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG015：GA097 被 2 条接续认领 | (26024.0, 233.875) / 图上像素 (1072, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG016：GA101 被 2 条接续认领 | (26073.375, 233.875) / 图上像素 (1467, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c01 | T_r04_c01_full_8px.png | CG017：GA101 被 2 条接续认领 | (26025.625, 233.875) / 图上像素 (1085, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c03 | T_r04_c03_full_8px.png | CG005：GA493 被 2 条接续认领 | (26777.375, 233.875) / 图上像素 (1659, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r04_c03 | T_r04_c03_full_8px.png | CG018：GA516 被 2 条接续认领 | (26778.875, 233.875) / 图上像素 (1671, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c04 | T_r02_c04_full_8px.png | CG006：GA577 被 2 条接续认领 | (26910.125, 469.125) / 图上像素 (1, 1959) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r03_c03 | T_r03_c03_full_8px.png | CG007：GA617 被 2 条接续认领 | (26945.0, 473.875) / 图上像素 (3000, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r03_c03 | T_r03_c03_full_8px.png | CG008：GA621 被 2 条接续认领 | (26952.75, 474.0) / 图上像素 (3062, 0) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c05 | T_r02_c05_full_8px.png | CG009：GA901 被 3 条接续认领 | (27594.0, 713.875) / 图上像素 (2752, 1) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c06 | T_r02_c06_full_8px.png | CG010：GA990 被 3 条接续认领 | (27989.75, 677.5) / 图上像素 (3198, 292) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c06 | T_r02_c06_full_8px.png | CG019：GA990 被 2 条接续认领 | (27983.5, 654.25) / 图上像素 (3148, 478) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c06 | T_r02_c06_full_8px.png | CG020：GA991 被 2 条接续认领 | (27989.75, 677.5) / 图上像素 (3198, 292) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c06 | T_r02_c06_full_8px.png | CG021：GA991 被 2 条接续认领 | (27983.5, 654.25) / 图上像素 (3148, 478) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r02_c06 | T_r02_c06_full_8px.png | CG022：GA993 被 2 条接续认领 | (27989.75, 677.5) / 图上像素 (3198, 292) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r01_c06 | T_r01_c06_full_8px.png | CG011：GA992 被 3 条接续认领 | (27989.75, 677.5) / 图上像素 (3198, 2212) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r01_c06 | T_r01_c06_full_8px.png | CG012：GA992 被 3 条接续认领 | (27983.5, 654.25) / 图上像素 (3148, 2398) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r01_c07 | T_r01_c07_full_8px.png | CG013：GA993 被 3 条接续认领 | (27983.5, 654.25) / 图上像素 (428, 2398) | stitch_pilot.py adjudicate_continuation_conflicts:1574 | 多条接续证据都落在阈值内，分不出高下 | 改规则 / 改阈值 / 补偏移观测 / 等用户裁决 |
| T_r03_c04 | T_r03_c04_full_8px.png | 验收块：节点 FP 13 / FN 2，边误连 16 | 全块 [26910.0,174.0,27310.0,474.0] | run_acceptance.py / eval5.py | FP/FN 在图面上是什么、误连是否集中某类走向 | 看图定性 FP/FN 成因：阈值 / 规则 / 补真值 |

判定逻辑总述：code/stitch_pilot.py `adjudicate_continuation_conflicts()`（第 1574–1790 行）；接续边生成 `bx_continuation_candidates()`（第 1792 行起）；阈值全在 code/config.py：第 426–448 行（召回/归并/切线/重叠）、第 472 行（冲突裁决位置容差 16 px）。图上像素换算：px_x=(x−x1)×8，px_y=(y2−y)×8（上原点）。

## 4. 解码后核对（sha256）

- `T_r04_c01_full_8px.png`：`0f6e4bac62845f362889bbb4ec6659fee0c94d34d27b24e2597f726c55bb4291`
- `T_r04_c03_full_8px.png`：`fb034280e3a1ef4ee44436d8cc5afd26cf81d96b038e1287c647e133e536888e`
- `T_r02_c04_full_8px.png`：`b4028ddfa06ac1ba51e30503cc79be161a772a3bccddf9bf272a81c2541cb287`
- `T_r03_c03_full_8px.png`：`9d75a00d5fb22879c3043917eca617e96f3ab70c71784d1c3431030814545602`
- `T_r02_c05_full_8px.png`：`c9bf2647f534df7265bec38f1afbb971a7d38cf51342c40766996b583adc6fba`
- `T_r02_c06_full_8px.png`：`895abeaa574c34c788c8bafbec373d70f7758d7a0621e9ed68b072fcb4e9751c`
- `T_r01_c06_full_8px.png`：`d1dcd772037eb8caaf0fb7e5df375911ec6a1a6b30779369b63ff9fa9a7598ca`
- `T_r01_c07_full_8px.png`：`0c1d5173f9ee43d7cc622e3e83f81931c21ad6f423f6a00dfeecfb125c1c2c5e`
- `T_r03_c04_full_8px.png`：`3fa0e1c8b5fade0a8b5e6e0773579d320464ea88962fc98ab872d12933749932`

解出来对不上就说明转坏了，不要接着审，先报。
