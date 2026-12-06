# GPT 第五轮独立复审反馈（main b8df0c0c，2026-12-06）

## 0. 审查范围与结论

审查基线：远程 main `b8df0c0ce7f7444e8aa7830936c81b19c6ff53ac`。

本轮读取并交叉核对：
- `code/stitch_eligibility.py`
- `code/stitch_pilot.py`
- `code/run_channel_fix.py`
- `code/test_stitch_eligibility.py`
- `code/test_stitch_preflight.py`
- `qa/stitch_pilot/stitch_eligibility_manifest.json`
- 第四轮反馈、核验与处置、测试原始输出、问题整改台账、提交映射表。

**结论：第四轮 P1-07 的根目录逃逸防护主体已实现；P1-06 仍有一个入口侧关键缺口，暂不能认定完全关闭。建议先修本报告 P1-08，再进入 16 块重跑。** 另有可移植性、路径语义和产物完整性问题需同步明确。

本轮没有在 ChatGPT 环境执行仓库测试，也没有重跑图像/拼接任务。以下测试数字是对仓库所提交原始输出的核对，不代表我独立运行通过。

## 1. 第四轮处置核验

### 1.1 P1-07：路径根目录边界校验——主体通过

核对结果：
- `_resolve_in_root()` 先要求非空字符串、拒绝绝对路径，再执行 `resolve()`，以 `is_relative_to(root)` 做路径分量包含判断，并拒绝根目录本身。
- 拼接入口对请求 JSON、manifest 登记 JSON、骨架 PNG 和 JSON 内 `skeleton_final_png` 做一致性检查。
- `load_tile()` 再次解析 JSON/骨架路径，防止直接调用绕过入口。
- 测试源码包含 JSON/PNG 的 `../`、根内符号链接指向根外、绝对路径、空路径、符号链接循环等负例；越界用例断言错误原因含“越界”，并断言无部分输出。

因此，针对“路径解析后逃出项目根目录”的主要漏洞，代码和测试已形成闭环。

**边界说明：当前实现并非拒绝所有符号链接。** `Path.resolve()` 会跟随符号链接；只要最终目标仍在项目根目录内，`_resolve_in_root()` 就会接受。现有 s21 只覆盖“根内链接指向根外”。如果本轮定义是“任何 symlink 均拒绝”，则还未达到该口径；需增加根内 symlink 正例/负例并明确策略。

### 1.2 P1-06：工作区 clean 双侧强制——生成端通过，入口端尚未真正闭环

生成端的改动属实：
- `git_status_porcelain()` 使用 `check=True`，失败会返回 dirty 标记；
- `classify_porcelain()` 将已跟踪改动和 `code/` 下未跟踪文件判为 dirty；
- `compute_rerun_required()` 要求 HEAD 与 frozen 一致且 `git_clean is True`；
- manifest 记录 `git_clean`、脏文件清单和 `current_head_sha`。

但是，**拼接入口的 `preflight_tiles()` 没有重新检查当前工作区，也没有把 manifest 的 `current_head_sha` 与当前 HEAD 比较。** 它只读取 manifest 中的两个历史布尔值：
- `rerun_required is False`
- `git_clean is True`

这只能证明“生成 manifest 当时声称 clean”，不能证明“现在执行拼接时仍然 clean”。

可复现的逻辑缺口：
1. 在 clean 的 HEAD X 生成 manifest，记录 `git_clean=true`、`rerun_required=false`；
2. 之后修改一个已跟踪的 `code/*.py`，或新增一个未跟踪的 `code/*.py`；
3. 不重新生成 manifest，直接调用 `stitch_pilot.main()`；
4. 当前 preflight 不调用 git、不比较 `current_head_sha`，因此这些改动不会触发拒绝；只要 tile 哈希未变，入口仍可能通过。

当前仓库 manifest 的 `rerun_required=true`，所以**当前这份清单会被拒绝**；但这个缺口会在 16 块重跑后生成 `rerun_required=false` 的正式清单时重新出现。这是下一阶段前必须关闭的门禁缺陷。

现有 s15–s18 只篡改 manifest 内的布尔值/字段，不模拟“manifest 生成后工作区再变脏”；生成端单元测试也只测分类函数和 rerun 判定函数。因此 68/68、38/38 并未覆盖上述入口时序。

**整改要求：**
1. 入口侧在正式拼接前重新取得当前 HEAD 和 git status；不可只信 manifest 快照。
2. 将当前 HEAD 与 manifest 的基线标识比较；不一致即整批拒绝。
3. 入口侧复用同一 clean 口径，尤其是已跟踪改动、删除/重命名、`code/` 下未跟踪文件、git status 非零退出。
4. 处理 manifest 自身是跟踪文件、生成后会变更的问题：明确排除规则或改用不自引用的代码树指纹；不能简单忽略所有 QA 文件。
5. 新增端到端回归：先生成 clean manifest，再修改 tracked code / 新增 untracked code / 改 HEAD / 模拟 git status 失败，逐项调用真实 `main()`，必须拒绝且输出目录不存在；对照 clean 基线仍通过。

建议将此项登记为 **P1-08（P1-06 入口侧复核缺口）**，在关闭前不要开始 16 块重跑。

## 2. 新发现与待明确事项

### P2-01：provenance 绝对路径可移植性——问题确认仍存在

生产端 `run_channel_fix.py`：
- `geom_path` 由 `spec.get("geom_path")` 或 `config.WORK_DIR / spec["geom"]` 得到；
- 写入 provenance 时直接保存 `"input_geom_path": str(geom_path)`。

eligibility 端虽然检查解析后路径必须位于项目根目录内，但**允许“绝对路径且目标仍在当前项目根内”**。这意味着同一项目复制到另一台机器/另一个根目录后，旧绝对路径仍指向原机路径，无法复现。第四轮核验文档已经实测异地 worktree 65 块全 blocked，当前 main 的生产端也尚未改为相对路径。

整改要求：
- 生产端统一把输入几何路径规范化为相对项目根的 POSIX 路径再写入 provenance；
- 入口/eligibility 对该字段拒绝绝对路径；相对路径再 resolve 并检查根目录边界；
- 增加“项目根目录整体迁移后仍可校验”的测试，而不只是同一临时目录内相对路径正例；
- 顺查 provenance 中其他可能含机器绝对路径的字段（尤其 command），区分“仅供审计显示”与“用于复现/读取”的字段。

该项已在台账登记，建议保持为 16 块重跑前置条件，而不是重跑后再补。

### P2-02：路径校验与实际读取之间仍有内容竞态窗口

preflight 对 JSON/PNG 计算哈希；之后 `load_tile()` 再次解析路径并读取文件，但没有把读取前/读取时的哈希与 manifest 中的 `json_sha256`、`skeleton_sha256` 再比较。路径边界的二次解析能防止直接路径逃逸，却不能证明文件内容在 preflight 后未被替换。

建议：
- 将已验证的 manifest 记录传入加载函数，加载前重新校验 JSON/PNG 哈希；或将输入文件以只读句柄/稳定快照方式固定；
- 至少增加测试：preflight 成功后、load_tile 前改写 JSON 或 PNG，必须拒绝，不能继续拼接。
- 如果项目明确保证执行期间输入目录不可变，也应写入运行约束并在入口检查/锁定，不能把“重新 resolve 路径”描述成已解决内容竞态。

### P2-03：本地 SHA ↔ 远程提交映射表没有跟上本轮推送

当前 `docs/提交映射表_本地远程.md` 仍标注 2026-12-03，表中没有第四轮报告引用的本地 `155e372`、`6fa8e3c` 与本轮远程 main `b8df0c0c` 的映射记录。manifest 的 `current_head_sha` 是本地 `6fa8e3c5...`，但当前映射表不能让第三方按文档找到对应远程树。

整改要求：
- 补齐本轮最终本地代码树与远程完整 SHA 的映射；
- 明确 `155e372` 是中间代码提交还是最终产物树；如只映射最终树，应明确说明；
- 让 manifest 的 `head_sha_note` 指向实际存在且已更新的映射记录；
- 用文件树/关键文件 blob SHA 对照证明映射，不只依赖提交说明文字。

## 3. 测试口径核对

仓库第四轮原始输出文件记录：
- `test_stitch_preflight.py`：68/68 PASS；
- `test_stitch_eligibility.py`：38/38 PASS；
- 文件头记录本地 HEAD `155e3729fc968b7f07f347f3d10234ea4f19ed9c`、Python 3.12.3、`PYTHONPATH=~/workspace/.pylibs`；
- 报告说明全套 10 个测试文件通过；
- 该远程提交没有关联的 GitHub Actions workflow run，也没有 commit status 记录。

因此可表述为：“仓库归档的本地原始输出记载 68/68、38/38 及全套测试通过”。不能表述为“GitHub CI 通过”，也不能说这是 ChatGPT 在独立环境复跑的结果。

此外，原始输出中的本地 HEAD 是 `155e372...`，manifest 的 `current_head_sha` 是 `6fa8e3c...`；反馈报告称两者是连续本地提交并有最终版本对应关系。应在映射表/核验文档中清楚区分测试运行代码快照、manifest 生成快照和远程推送树，避免把三个版本号混成同一基线。

## 4. 当前 manifest 状态

远程 main 中的 eligibility manifest 记录：
- frozen code version：`62f61a1fc45a9176f4cef04e0113e27944ff3282`
- current local HEAD：`6fa8e3c5fceea52e640af84e2148605db9a55ef9`
- `git_clean=true`
- 49 eligible / 16 version_mismatch
- `rerun_required=true`（HEAD 与 frozen 不一致）

这与“当前不允许拼接”的门禁结果一致。49/16 是 eligibility 统计，不是 49 块已经通过最终拼接质量验收。

## 5. 第五轮处置建议顺序

1. 先修 P1-08：入口实时核验当前 HEAD/工作区；补真实入口时序负测。
2. 同步明确 symlink 策略，并补根内 symlink 测试。
3. 16 块重跑前，把 input_geom_path 改成相对路径；做异地 clean checkout 迁移复现。
4. 补齐本地 SHA 与远程提交树映射。
5. 对 preflight→load 的文件内容竞态增加保护/测试。
6. 上述阻断项复审通过后，再按既定计划重跑 16 块；重新生成清单并远程回读；最后才进入 65 块拼接。

**第五轮最终判断：P1-07 主体通过；P1-06 不能整体关闭（入口只验证 manifest 快照，没有验证当前工作区）。暂缓 16 块重跑与 65 块全量拼接。**
