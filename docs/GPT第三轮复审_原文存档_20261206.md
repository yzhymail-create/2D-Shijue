# GPT 第三轮复审反馈：eligibility 门禁闭环与拼接入口校验

- 审查基线：`main` 提交 `b520122c067218986c0963d6f93441bb48cdfa86`
- 审查日期：2026-12-06
- 审查性质：GitHub 文件/提交静态复审；未在本审查环境执行项目测试，也未运行 16 块重跑或 65 块拼接。
- 本报告目的：核实第二轮整改，并指出进入扩围/全量拼接前仍需关闭的风险。

## 一、结论

**第三轮复审暂不通过。当前不建议重跑 16 块，更不建议启动 65 块全量拼接。**

第二轮提出的三项问题，代码和说明文档显示已有实质整改：

1. geometry 文件路径/哈希检查：增加了路径缺失、文件不存在、哈希不一致等负向处理和测试。
2. `code_version` 与 `provenance.code_version_full_sha`：生产端使用同一变量写入两个字段，eligibility 端增加交叉一致性检查。
3. 测试统计：文档已统一更新为 26/26，并解释原 23 项与新增 3 项的关系；eligibility 专项测试文件另列 15/15。

但以下三项仍是扩围前的阻断项（P1-04～P1-06）。

## 二、第三轮新增问题

### P1-04：代码版本字段缺少严格 SHA 格式校验

**涉及文件**
- `code/run_channel_fix.py`
- `code/stitch_eligibility.py`
- `code/test_stitch_eligibility.py`

**观察到的实现**
- 生产端通过 git 获取版本号；获取失败时存在回退为字符串 `"unknown"` 的路径。
- eligibility 端目前检查两个版本字段非空且相互相等，但没有充分验证其为完整、有效的 40 位十六进制 Git commit SHA。

**风险**
如果生产端处于非 Git 环境、Git 命令失败，或版本字段被错误写成其他非空字符串，只要两个字段相等，就可能绕过“代码版本可追溯”的本意。字段相等不等于版本身份有效。

**整改要求**
1. 对 `code_version` 和 `provenance.code_version_full_sha` 分别执行严格格式校验：必须是 40 位十六进制 SHA（若项目明确采用其他 SHA 长度/算法，应在文档中统一定义并按该定义验证）。
2. 任一字段为空、为 `unknown`、长度不符或含非十六进制字符，均判为 blocked/incomplete，不得 eligible。
3. 保留两个字段必须严格相等的校验。
4. 生产端无法取得有效 Git SHA 时，应明确写入失败状态/错误原因，不得以 `unknown` 作为可通过的版本标识。

**必须增加的负向测试**
- 两个字段都为 `unknown`；
- 两个字段都是相同的短字符串；
- 两个字段都是相同的非十六进制字符串；
- 一个字段有效、另一个字段无效；
- 两字段格式均有效但内容不一致；
- 两字段均为有效且一致的 40 位 SHA，才允许通过该项校验。

**验收标准**
以上负向样例全部被阻断；仅有效且一致的版本 SHA 可通过。

### P1-05：拼接入口没有强制消费 eligibility 清单

**涉及文件**
- `code/stitch_pilot.py`
- `code/stitch_eligibility.py`
- `qa/stitch_pilot/stitch_eligibility_manifest.json`
- `docs/下一步方案_拼接扩围与统一管线_20261205.md`

**观察到的实现**
- `stitch_pilot.py` 中仍存在静态硬编码的 `TILES` 列表（当前代码审查看到的是固定 14 块）。
- 对该入口的静态检查未发现其读取或调用 eligibility manifest/校验逻辑。
- 方案文档则要求扩围时依据 eligibility manifest，逐块确认通过后才能拼接。

**风险**
eligibility 清单目前可能只是人工参考材料，而不是拼接执行前的强制门禁。即使清单把某块标记为 `version_mismatch`、`blocked` 或 `incomplete`，拼接入口仍可能因静态列表而直接处理该块。这样会出现“门禁报告正确，但实际执行绕过门禁”的情况。

**整改要求**
在拼接入口增加 fail-closed preflight，至少做到：

1. 拼接请求中的每个 tile 必须能在指定 manifest 中找到唯一记录。
2. 每个 tile 的状态必须明确为 `eligible`；其他状态一律中止，不得继续。
3. 请求 tile 缺失于 manifest、重复、manifest 缺失/无法解析、manifest 版本与当前代码/输入批次不匹配时，均应中止。
4. 拼接入口实际读取的输入 JSON 路径及文件哈希，应与 manifest 中登记的路径/哈希一致；不能只验证 tile 名称。
5. 在所有门禁检查完成前，不得开始读取并处理拼接数据或写出部分结果。
6. 将当前静态 `TILES` 列表改为由经过校验的 manifest/显式请求生成，或在保留静态列表时逐项强制校验；不得存在旁路入口。

**必须增加的入口级测试**
- 正常 eligible tile 可以进入拼接；
- manifest 中 tile 为 `version_mismatch` 时入口拒绝；
- tile 为 `blocked` / `incomplete` 时入口拒绝；
- 请求 tile 不在 manifest 中时入口拒绝；
- manifest 文件缺失、损坏或为空时入口拒绝；
- manifest 中登记的输入文件被删除或哈希改变时入口拒绝；
- 混合请求中只要有一个 tile 不合格，整个批次在任何拼接输出产生前失败。

**验收标准**
直接调用拼接入口即可证明门禁生效；不能依赖操作者先手动运行 eligibility 脚本。应有测试证明不合格输入无法进入拼接阶段，且失败时不产生部分拼接结果。

### P1-06：测试与 manifest 未绑定到最终提交，复现基线不成立

**涉及文件**
- `qa/stitch_pilot/stitch_eligibility_manifest.json`
- `docs/GPT第二轮复审_核验与处置_20261206.md`
- `code/test_stitch_eligibility.py`
- 相关测试/生成脚本

**观察到的记录**
第二轮核验材料说明，测试和 manifest 是在本地 HEAD `047671f1a3c0d837b4f7b9f5a16060b8a19500d0` 且存在未提交修改的工作区中生成。当前复审基线则是 main `b520122c067218986c0963d6f93441bb48cdfa86`。manifest 内的 `current_head_sha` 记录为 `047671f...`，与本轮 main 审查提交不同。

**风险**
当前提交中的代码、测试、manifest 不一定来自同一个可复现的干净工作树。仅凭“本地测试通过”和 manifest 数量统计，不能证明最终提交 `b520122c` 的代码通过了这些测试，也无法可靠追溯 65 块清单由哪个确切代码版本生成。

**整改要求**
1. 在干净 checkout 的 `b520122c`（或修复后的最终候选提交）上重新执行完整测试。
2. 生成新的 eligibility manifest；manifest 中的 `current_head_sha` 必须等于实际生成时的 HEAD。
3. 生成前检查工作区 clean；若允许 dirty 工作区，必须记录 dirty 状态和 diff hash，并明确禁止把它当作可复现正式基线。建议正式 manifest 只允许 clean 工作区生成。
4. 测试报告必须记录：完整 commit SHA、工作区 clean 状态、执行命令、Python/运行环境版本、测试总数/通过数/失败数、manifest 生成命令及输出摘要。
5. 最终提交后从远程重新读取文件，确认测试报告、manifest 与代码确实属于同一提交链。

**验收标准**
干净 checkout 的最终候选提交可从头复现测试和 manifest；HEAD SHA 一致；无未提交改动；测试结果与报告数字一致。

## 三、当前 manifest 的数据核对

本轮读取到的 `qa/stitch_pilot/stitch_eligibility_manifest.json` 汇总为：

| 项目 | 数量/值 |
|---|---:|
| 清单总块数 | 65 |
| eligible | 49 |
| version_mismatch | 16 |
| eligible 但带阻断原因 | 0 |
| 非 eligible 但没有原因 | 0 |
| frozen_code_version | `62f61a1fc45a9176f4cef04e0113e27944ff3282` |
| current_head_sha | `047671f1a3c0d837b4f7b9f5a16060b8a19500d0` |
| rerun_required | `true` |

上述计数内部一致，但 manifest 的生成 HEAD 与本轮 main 基线不同，故不能把这份 manifest 当作 `b520122c` 的最终可复现门禁结果。

## 四、建议整改与执行顺序

请严格按以下顺序推进，不要跳步：

1. **先修 P1-04**：严格验证完整 SHA 格式，补齐负向测试。
2. **再修 P1-05**：把 eligibility 校验集成到真实拼接入口，确保 fail-closed。
3. **再处理 P1-06**：在干净工作区、最终候选提交上重跑测试并重建 manifest。
4. 提交代码、测试、报告和新 manifest；报告逐条回复 P1-04/P1-05/P1-06，提供文件路径、代码位置、测试命令、真实输出和 commit SHA。
5. GPT 第四轮复审通过后，才允许重新运行 65 块 eligibility。
6. 用新 manifest 确认 49/16 等状态是否变化，再单独重跑应重跑的块。
7. 重跑完成后重新生成清单、冻结输入与代码版本，再运行拼接基线。
8. 基线验收通过后，才逐步扩围；统一管线仍应放在阶段数据契约和各阶段结果闭环之后。

## 五、需要 Muse 逐项回复的内容

请勿只回复“已修复/测试全绿”。请按下表逐项提供可核验证据：

| 编号 | 必须回答 |
|---|---|
| P1-04 | SHA 校验具体实现在哪个文件/函数？`unknown`、短 SHA、非十六进制等负向测试分别是什么结果？ |
| P1-05 | `stitch_pilot.py` 的哪个入口强制读取 manifest？如何保证缺失、损坏、状态不合格或哈希不匹配时 fail-closed？入口级测试输出是什么？ |
| P1-06 | 测试和 manifest 是否在 clean checkout 上生成？HEAD SHA、clean 状态、命令、环境、测试统计和 manifest SHA 是什么？ |

## 六、审查边界与说明

- 本轮已静态读取并交叉核对第二轮整改说明、eligibility 实现与测试、65 块 manifest、拼接入口、通道修复生产代码、方案文档及一个实际 channel-fix JSON 样例。
- 本轮没有在当前审查环境执行项目测试，没有实际重跑 16 块，也没有执行 65 块拼接。
- 本轮没有发现可核实的 GitHub Actions workflow run 或 commit status；因此不能将“GitHub Actions 通过”作为验收依据。
- 本报告指出的是进入下一阶段前的门禁缺口，不代表此前所有算法或识别效果均已复核通过。

**最终意见：P1-04、P1-05、P1-06 全部关闭并提供可复现证据之前，暂停 16 块重跑和 65 块全量拼接。**
