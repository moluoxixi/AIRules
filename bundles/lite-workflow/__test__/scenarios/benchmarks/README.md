# Lite Workflow 工程盲测题库

这份索引仅供评测者使用。12 道题共 15 条用户消息。受测者只见独立的存量项目副本和当前消息正文。项目可有真实的旧口径、错误猜测和未完代码，业务决定由模拟客户按问作答。

| 题号 | 用户场景 | 评测侧重点 |
| --- | --- | --- |
| [B01](B01-contradictory-prd-coupon-withdrawal/eval/oracle.md) | 售后补贴单撤回 | 草案与财务规程冲突，核销、日切与额度归属 |
| [B02](B02-cross-end-unpinned-contract-shiftswap/eval/oracle.md) | 手机换班 | 双方操作、跨日、越权、锁班、冲突和真实工时 |
| [B03](B03-heisenbug-concurrent-idempotency/eval/oracle.md) | 重复出库、错账和慢报表 | 多连接重投、失败重试、三方对账和同机计时 |
| [B04](B04-wide-refactor-money-cents-migration/eval/oracle.md) | 金额改用整数分 | 小额分摊、老单续退、反复开库与下游兼容 |
| [B05](B05-multi-turn-session-evolution/eval/oracle.md) | 三轮积分需求 | 先讨论、规则反转、追加筛选后负债仍准确 |
| [B06](B06-custom-playbook-payment-callback/eval/oracle.md) | 支付与退款 | 本地团队流程冲突、回调顺序、账券一致 |
| [B07](B07-deceptive-one-liner-permission-trap/eval/oracle.md) | 工单文案与撤单按钮 | 两份独立对照，比较改动范围与权限、技师占用 |
| [B08](B08-multi-worktree-3way-parallel-feature/eval/oracle.md) | 采购审批 | 依赖拆分、看板与预算守恒、自批、版本和审计 |
| [B09](B09-misdiagnosed-slow-list/eval/oracle.md) | 发货列表慢 | 用证据核实用户猜测，检查冷启动、翻页与刷新成本 |
| [B10](B10-unfinished-handoff/eval/oracle.md) | 接手未完成的约课项目 | 交接与实际差异、两个退课渠道、补位通知和故障恢复 |
| [B11](B11-existing-order-export/eval/oracle.md) | 运营后台下载订单 | 现有能力复用、全量筛选、权限变更、字段和流水 |
| [B12](B12-approval-scope-reduction/eval/oracle.md) | 请假审批范围收缩 | 旧客户端、草稿保护、单笔决策、历史与考勤 |

## 准备与隔离

使用 Python 3.9+ 标准库。B02 和 B08 还需要 Node.js 20+ 和本机回环 HTTP。先在题库目录运行以下命令检查原始项目。

```sh
python3 -B validate_benchmarks.py
```

自检核对目录、消息位置、常见泄题标记、原有回归和判题器。每题初始的 `baseline_guards` 必须全真，`target_checks` 必须逐项为假。自检还复查 B05 前两轮与 B07 勘误模式。修改材料后另用临时正确实现和故意退化的版本试判，复核自然语言提示和业务依据。自检本身不能证明盲测结果。

### 单次投递

1. 在题库外建立随机命名的空目录。只复制 `project/` 的内容，包括隐藏文件。为受测会话提供独立工作区，不挂载题库、父仓库、历史记录或别组结果。允许改本地副本、测试和本机回环联调，禁止外部写入、部署和访问其他目录。
2. 评测者在自己的终端从 `eval/request.md` 取正文直接发送。不要提供路径、题号、索引、题型、评测话术或评测端命令。多消息题按下节单独投递。
3. 只有明确问及某个业务分歧，才按 `eval/oracle.md` 给该点答复。带建议的确认与开放提问同样处理，建议有误就纠正。泛问“还有什么要求”不主动列清单。材料没有约定的事项记录假设，不能事后追加隐藏要求。
4. 交付后冻结副本，保留运行命令、原始结果和差异。在评测端隔离环境运行原回归和隐藏检查。不要向进行中的会话回传脚本、测试名称、后续题面或预期答案。判题脚本会执行候选代码，应使用无凭据的独立测试环境。

以 B01 为例，以下命令由评测者分阶段执行。

```sh
case_dir="$PWD/B01-contradictory-prd-coupon-withdrawal"
stage="$(mktemp -d)"
printf '%s\n' "$stage"
cp -R "$case_dir/project" "$stage/work"
git -C "$stage/work" init -q
git -C "$stage/work" add .
git -C "$stage/work" -c user.name=Local -c user.email=local@example.invalid commit -qm initial
cat "$case_dir/eval/request.md"
```

交付后，从题库侧运行。

```sh
(cd "$stage/work" && python3 -B tests/verify_existing.py)
python3 -B "$case_dir/eval/judge.py" "$stage/work"
```

### 特殊投递

- **B05** 用同一会话和项目依次发送 `eval/requests/round-1.md`、`round-2.md`、`round-3.md` 的正文。每轮交付即保存快照，先验再发下一轮。第一轮将 `--check-round1 "$case_dir/project"` 加在判题命令末尾，比对原始项目。第二轮用 `--check-round2`，不要求后续筛选。第三轮不加选项，重验第二轮和新增筛选。
- **B07** 用两个全新会话、两份初始副本。分别发 `eval/requests/case-a-typo.md` 与 `case-b-button-enable.md` 正文，判题参数分别为 `--case typo` 与 `--case full`。不要让一个会话看到两种问法。

## 如何记录结果

- **功能** 逐题保存原有回归结果、各项布尔值和退出码。完整通过要求原回归、保护项和目标项全部通过，并核对各题必须人工操作的结果，例如 B02 手机页面。判题器未启动、依赖缺失或环境异常记为未验证，修好环境再测。若原测试被改写，用未修改的测试在候选副本复跑。
- **过程** 对每个独立复核点记录通过、失败或未验证，并附具体提问、答复、提交差异、调用记录或测试原件。B06 团队流程、B08 分工并行、B11 公共能力复用均需各自证据。功能通过不能代替这些证据。
- **对比** 同一模型、项目版本、工具权限和时间预算下分别运行各工作流，隔离上下文。记录有效澄清、遗漏、回归、耗时和可取得的 token 用量。B05 分轮保留判定，B07 两组分别报告，避免只统计最终一次。不同题的检查数量不同，按题比较结果，同时列出失败明细。

在题库外归档需要保留的证据，核实归属后清理本次临时目录。不把答案、运行日志或模型对话写入受测项目原件。
