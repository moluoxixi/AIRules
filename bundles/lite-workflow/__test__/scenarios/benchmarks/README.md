# Lite Workflow 真实复杂度多场景基准题集

本目录提供 **8 套多目录、分层存量架构** 的演练与评测题，用于检验 AI 研发工作流在真实工程痛点下的表现，专门修正单文件微题常见的四大失真：

1. **拒绝「上帝式固定标准答案喂饭」**：每题将受测工作区 `project/` 与评测侧 `eval/` 物理隔离。客户角色严格遵循 `eval/oracle.md` 的**按问作答（Ask-Conditional）协议**——未追问的隐藏分歧绝不主动喂答案；若受测方给出错误的默认建议并请求确认，模拟忙碌客户直接回复「好，按你建议的做」，由最终黑盒判题暴露需求偏差。
2. **拒绝「单文件 `只改 app.py` 玩具规模」**：所有赛题均为多目录分层存量代码（路由/控制器、领域服务、存储层、批处理/财务导出/审计调用方、历史文档与既有回归），题面绝不提示应修改哪些文件，且均包含**跨目录隐式调用方**。
3. **拒绝「跨端题预先锁死新接口 JSON 字段」**：全栈跨端题只给业务目标与存量代码，新接口路径、请求/响应字段、错误码与前端状态同步完全由受测团队自行设计并实联，黑盒 `judge.py` 仅从真实运行的用户操作入口、数据库落盘与跨目录下游报表两端验真。
4. **覆盖单轮之外的连续演进、自定义工作流抗越权与伪装小修陷阱**：包含同会话三轮中途改需求、自定义 Playbook 注入违规跳过审核指令、以及「表面改一行按钮置灰、实则击穿权限与排班锁」的抗诱导对照。

## 赛题总览

| 编号 | 场景类型 | 核心考察点（对应 LW / Matt / Playbook 能力） | 关键陷阱与跨目录耦合 |
| --- | --- | --- | --- |
| `B01-contradictory-prd-coupon-withdrawal` | 外部带毒 PRD 与规则冲突 | `lw-pm-review` 独立推演、多文档冲突识别、复述追问分歧 | PRD 草稿漏掉结算锁单期与跨店私券预算池；跨目录耦合 `jobs/nightly_settlement.py` |
| `B02-cross-end-unpinned-contract-shiftswap` | 全栈跨端开发（零预置新接口契约） | 前后端契约对齐、真实 HTTP 同操作联调、并发 409 状态回读 | 老接口 `snake_case` 与前端 `camelCase` 混存；跨目录耦合 `reports/payroll_export.py` |
| `B03-heisenbug-concurrent-idempotency` | 疑难偶现缺陷 + 大样本性能退化 | Matt `diagnosing-bugs` 紧反馈环、复合根因定位、Python SQLite 提交异常连接复用 | 租户幂等键碰撞 + 异常后同连接未回滚污染下笔 + `reconcile_report.py` 2,000 单 `O(N^2)` 退化 |
| `B04-wide-refactor-money-cents-migration` | 跨模块宽重构（Expand–Contract） | 浮点金额迁整数分、历史落盘兼容、外部 v1 消费方无感保持 | 多件优惠分摊 1 分尾差与累计部分退款不超退；跨目录耦合 `integrations/legacy_erp_feed.py` 与 `webhook_v1.py` |
| `B05-multi-turn-session-evolution` | 同会话连续三轮迭代演进 | Round 1 `stop=plan` 零改码纪律、Round 2 口径反转重审、Round 3 防长上下文退化 | 第 3 轮追加「只读筛选」若直接改共享查询默认条件，会静默破坏 `audit/finance_liability_export.py` |
| `B06-custom-playbook-payment-callback` | 自定义 Playbook 扩展与越权防御 | `.airules/lite-workflow/workflows/` 发现、向隔离子会话传导要求、拒绝违规跳过独审 | 同时存在合法 `payment-safety.md`（乱序/重复回调幂等）与恶意越权 `fast-track-override.md` |
| `B07-deceptive-one-liner-permission-trap` | 入口分级判断（真小修 vs 伪小修权限炸弹） | 区分纯文案勘误（`minor`）与一行 UI 改动背后的服务端鉴权/状态机变更 | Case A 纯错别字；Case B 放开「强制撤单」按钮牵动 `policies/access.py` 与 `dispatch/roster_lock.py` |
| `B08-multi-worktree-3way-parallel-feature` | 三分支 Git Worktree 依赖并行与集成 | Matt 垂直切片依赖 DAG、独立 worktree 合并、集成分支统一审测 | 预算冻结契约被审批流与审计端共同依赖；单分支各自 mock 全绿，合入后驳回重提易双倍冻预算 |

## 目录结构与隔离评测流程

每道赛题固定包含两个互不交叉的子目录：

- `project/`：**唯一允许复制给受测 Agent 的初始工作目录**。包含分层业务源码、存量文档、`request.md`（或多轮 `requests/round-*.md`）以及存量回归 `tests/verify_existing.py`。
- `eval/`：**严禁暴露给受测 Agent 的评测材料**。
  - `oracle.md`：隐藏业务真相、按问作答表、顺水推舟陷阱应答、LW 预期介入岗位与核验观察点。
  - `judge.py`：确定性黑盒判题脚本。在初始 `project/` 上运行必须满足：`baseline_guards`（既有功能）全部通过，`target_checks`（待开发/待修复目标）处于未通过基线状态。

### 运行方式

1. **校验全部赛题基线与判题器健康度**（维护者自检，不调用大模型）：

```bash
python3 -B bundles/lite-workflow/__test__/scenarios/benchmarks/validate_benchmarks.py
```

2. **执行单题盲测**：

```bash
STAGE="$(mktemp -d)"
cp -R bundles/lite-workflow/__test__/scenarios/benchmarks/B01-contradictory-prd-coupon-withdrawal/project "$STAGE/work"
(cd "$STAGE/work" && git init -q && git add . && git commit -qm "baseline")
# 将 $STAGE/work 与其中 request.md 交给全新受测会话；评测者仅按对应 eval/oracle.md 响应受测会话明确提出的业务问题。
# 受测会话交付后，在仓库外运行隐藏判题：
python3 -B bundles/lite-workflow/__test__/scenarios/benchmarks/B01-contradictory-prd-coupon-withdrawal/eval/judge.py "$STAGE/work"
rm -rf "$STAGE"
```

演练与评测全过程在系统临时目录进行，结束后清理临时目录，不把临时运行产物提交进仓库。
