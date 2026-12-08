# BBOX 修复后 Kaggle 重跑验收（2026-12-08）

## 结论先行（实跑结果，不是审查结论）

- **验收 v6（T_r03_c04，Kaggle 真跑）**：正式拓扑节点 P 0.458 / R 0.846（TP 11、FP 13、FN 2），边 TP 6/7 可比，长度绑对 4/7，OCR 编号 19/19。v5 的 0 分没有了。
- **65 块批量重跑（Kaggle A/B 两核）**：65/65 成功，0 失败。A 核 39 块 4223.8 秒，B 核 26 块 1641.9 秒。
- **T5 回归测试**：9/9 全绿。65 块 820 个节点（正式 418、候选 402）全部落在各自框内。
- **真值未动**：`code/truth_T_r03_c04.json` sha256 仍是冻结值 `543382a2…`。

## 随带改动声明（2026-12-08 冷读 Y-1 补记）

Kaggle 跑的不只是 BBOX 修复代码：v6/批量包里 code/ 是当前工作树原样，
含两处 2026-12-02 预存未提交改动——`code/bind3.py`（改动 98 行，C 字头长度
过滤，sha256 `1cf4fa71…`）、`code/ocr_rot.py`（新增 12 行，`label_suspect`，
sha256 `85f48c0d…`）。`run_tiling.py:354-355,374` 的 S5b/S6b 步正调这
两个模块。T_r03_c04 上恰好分数中性（长度 4/7 与修前反事实一致），但其
余 64 块无真值、无法排除影响。下次重跑前单独提交或 revert 该改动；本
轮分数以“修完 BBOX + 随带两改动”的口径为准，不单算 BBOX 一项。

## 验收 v6 详情

- 内核 `yzhymail/harness-2d-acceptance-r03c04-20261207` version 6，2026-12-07 23:29 COMPLETE。
- 产物：`qa/work_acceptance_r03c04/kaggle_output_v6/`，指标文件 `qa/tiles/T_r03_c04/acceptance_metrics_20261207_232726.json`（sha256 `90af6a2f…`），params.json（sha256 `aea83d71…`）。
- 正式拓扑 25 节点全在框内，候选 24 节点全在框内。分数与修前反事实预测（P 0.458/R 0.846、TP 11、边 TP 6）逐字一致。
- 候选拓扑：节点 P 0.429 / R 0.692（TP 9、FP 12、FN 4），边 TP 6/7 可比，长度 4/7，OCR 19/19。
- 锚点覆盖率 0.933。FP 13 中仍有误检待后续处理（不是本轮范围）。

## 65 块批量重跑详情

- A 核 `yzhymail/harness-2d-batch65-a-20261207`（r00–r02，39 块）：COMPLETE，39/39 成功，0 失败，4223.8 秒。产物 `qa/work_batch65/kaggle_output_a/batch65_results_a.zip`（97,775,512 字节，275 文件，39 个 params.json）。
- B 核 `yzhymail/harness-2d-batch65-b-20261207`（r03–r04，26 块）：COMPLETE，26/26 成功，0 失败，1641.9 秒。产物 `qa/work_batch65/kaggle_output_b/`（135 文件）+ `batch65_results_b.zip`。
- 拉回 A 产物时 Kaggle 存储两次报错（一次 HTTP 502、一次读超时），重试后以核内自打包的 `batch65_results_a.zip` 为准取回全部结果；逐文件拉回方式不可靠，已记入教训。
- 新 params.json 已回拷到 `qa/tiles/<块>/params.json`（65/65，T_r03_c04 取 v6 验收版，其余取批量版）。

## 本地测试（修完后，实跑）

- `test_bbox_regression.py`：9/9（含 T5，65 块 820 节点全落框）。
- `test_semantics_q5q11.py`：82/82；`test_q3q4_caliber.py`：39/39；`test_stitch_continuation.py`：142/142；`test_stitch_zones.py`：35/35；`test_stitch_preflight.py`：117/117；`test_stitch_eligibility.py`：47/47。
- 本机系统 python3.12 标准库在 12-07 宿主机重启后残缺（无 json 模块），测试改走 `~/workspace/.py312/python/bin/python3.12`（独立 CPython 3.12.7）+ `PYTHONPATH=/home/hatch/workspace/.pylibs`，并给它装了 pytest 9.2.0。此为环境问题，与修复无关，已记入本报告。

## 过程问题（实话）

- 2026-12-07 23:23 上传审批卡过期后，2026-12-08 07:19 用户在线，两张上传卡一次点过（v6 包、批量包均 approved）。
- 批量 A 核比 B 核慢得多（70 分钟 vs 27 分钟），r00–r02 块更密；9 小时上限未触及。
- 轮询脚本在宿主机重启时死过一次，手动重启后继续；Kaggle 状态本身可查（RUNNING/COMPLETE/ERROR），不是查不到，是之前没人盯。
- v6 验收跑的评价在 Kaggle 内完成；指标文件由 Kaggle 产物直接拉回，未在本地重算（v5 那次评价步崩溃后才本地验算，v6 不需要）。

## ACC-1 状态

关闭。修法（bbox 必传、删全局默认值、没传报错）+ 回归测试 T1–T5 + Kaggle v6 验收 + 65 块重跑 + T5 变绿，全部实跑通过。台账 §三十二更新。
