# AIRules 项目分发架构设计方案 V3

## 一、设计目标

AIRules 统一采用 **Common 公共能力层 + Bundle 工作流层** 的项目级分发架构。

- 安装任意 Bundle，自动获得完整的公共工具和通用技能。
- `development` 归入公共能力层，取消独立 Bundle 身份。
- 所有 Bundle 共享公共能力，避免重复安装。
- 记忆服务独立于工作流，通过安装命令选择。
- 浏览器测试统一使用 Ego Browser。
- 公共能力与 Bundle 可以独立更新和维护。
- 项目之间相互隔离，不修改用户全局配置。

## 二、整体架构

```text
                    AIRules
                       │
          ┌────────────┴────────────┐
          │                         │
        Common                   Bundles
       公共能力层                 工作流层
          │                         │
    ┌─────┼─────┐            ┌──────┼──────┐
    │     │     │            │      │      │
  Tools Memory Skills       Matt    LW   Trellis
    │     │     │            │             │
    │     │     │        Moluoxixi   Superpowers
    │     │     │
    └─────┴─────┴────────────┬──────────────┘
                             │
                       Host Adapter
                             │
                   ┌─────────┴─────────┐
                 Codex             Claude Code
```

Common 负责统一的开发基础环境，Bundle 负责具体的工作方法与业务流程，Host Adapter 负责不同 AI 宿主的适配。

## 三、项目安装目录

```text
project/
├── .airules/
│   ├── config.yaml
│   │
│   ├── common/
│   │   ├── manifest.json
│   │   ├── tools/
│   │   │   ├── codegraph/
│   │   │   ├── context-mode/
│   │   │   ├── context7/
│   │   │   ├── ast-grep/
│   │   │   └── ego-browser/
│   │   │
│   │   ├── memory/
│   │   │   └── hindsight/          # 或 basic-memory
│   │   │
│   │   ├── skills/
│   │   │   ├── create-skill/
│   │   │   ├── spec-organization/
│   │   │   └── ego-browser/
│   │   │
│   │   └── development/
│   │       └── skills/
│   │           ├── grilling/
│   │           ├── teach/
│   │           ├── to-questionnaire/
│   │           ├── wait-what/
│   │           ├── writing-for-agents/
│   │           └── frontend-design/
│   │
│   └── bundles/
│       ├── matt/
│       │   ├── manifest.json
│       │   └── skills/
│       │
│       └── lite-workflow/
│           ├── manifest.json
│           ├── skills/
│           ├── agents/
│           ├── commands/
│           └── scripts/
│
├── .agents/
│   └── skills/
├── .codex/
│   ├── agents/
│   └── config.toml
├── .claude/
│   ├── skills/
│   ├── agents/
│   └── commands/
└── .mcp.json
```

`.airules/` 统一管理项目安装资产、配置、版本和归属关系。

宿主原生目录负责技能发现、角色加载和工具调用。安装器统一管理这些目录中的受管内容。

## 四、Common 公共能力

### 4.1 默认必装工具

**安装任何一个 Bundle 都必须提供以下六项能力。**

| 工具 | 核心职责 |
|---|---|
| Hindsight | 持久化记忆、知识沉淀、跨会话检索 |
| CodeGraph | 代码关系图谱、调用链分析、影响范围分析 |
| Context Mode | 上下文管理、大量输出处理、上下文压缩 |
| Context7 | 第三方库、框架及 API 文档查询 |
| ast-grep | 语法树搜索、结构化代码分析与重构 |
| Ego Browser | 浏览器操作、UI 验证、功能测试与缺陷复现 |

安装器根据工具特性选择 CLI、MCP、插件或 Skill 接入方式。

安装时执行以下检查。

1. 检测本机已有工具及版本。
2. 优先复用满足要求的工具。
3. 安装缺失的依赖或提供对应的项目接入配置。
4. 配置所选 AI 宿主。
5. 检查工具实际可用性。
6. 记录安装版本、来源和验证结果。

外部服务未启动、缺少凭据或宿主尚未授权时，应明确报告未就绪状态。

### 4.2 记忆服务

统一使用单一记忆服务机制。

| 模式 | 记忆服务 | 使用场景 |
|---|---|---|
| 默认模式 | Hindsight | 团队协作、共享记忆 |
| 个人模式 | Basic Memory | 个人开发、本地 Markdown 记忆 |

默认安装：

```bash
airules install lite-workflow
```

个人模式：

```bash
airules install lite-workflow --memory basic-memory
```

显式指定 Hindsight：

```bash
airules install lite-workflow --memory hindsight
```

记忆服务遵循以下规则。

- 首次安装确定记忆服务。
- 后续安装其他 Bundle 自动沿用。
- 同一项目中的所有 Bundle 使用相同的记忆服务。
- 个人模式不额外安装 Hindsight。
- 切换记忆服务时保留历史数据。
- 不自动迁移、上传或删除原有记忆。
- 个人选择保存在当前项目的本地安装记录中，避免影响其他团队成员。

### 4.3 公共 Skills

#### 基础通用

| Skill | 职责 |
|---|---|
| `create-skill` | 创建和维护 Agent 技能 |
| `spec-organization` | 整理文档目录、规范与索引 |

#### 开发通用

| Skill | 职责 |
|---|---|
| `grilling` | 深入追问、检验方案和决策 |
| `teach` | 技术教学与学习进度管理 |
| `to-questionnaire` | 将待确认问题整理成问卷 |
| `wait-what` | 重新解释复杂内容 |
| `writing-for-agents` | 编写适合 AI 使用的文档和规则 |
| `frontend-design` | 前端设计与界面实现 |

#### 测试通用

| Skill | 职责 |
|---|---|
| `ego-browser` | 浏览器操作与自动化测试 |

#### 记忆相关

| 记忆服务 | 配套能力 |
|---|---|
| Hindsight | `hindsight-memory`、`hindsight-docs` |
| Basic Memory | Basic Memory 项目读写与检索指引 |

默认 Hindsight 模式下，共提供 **11 个公共 Skills**。

### 4.4 停止分发的能力

以下四项彻底退出 AIRules 分发体系。

| 移除内容 | 处理方式 |
|---|---|
| `grill-me` | 保留 `grilling` |
| `handoff` | 使用各工作流自身的任务接续与交接机制 |
| Sequential Thinking | 移除 MCP 分发 |
| Playwright | 浏览器测试统一使用 Ego Browser |

默认安装、可选扩展、独立分发包和远程安装均不再提供上述四项。

用户自行安装的内容不受影响。

## 五、Ego Browser 测试体系

所有 Bundle 统一复用 Ego Browser 的测试能力。

| 场景 | 验证内容 |
|---|---|
| 功能测试 | 点击、输入、提交、页面跳转 |
| UI 验收 | 布局、颜色、间距、字体、交互状态 |
| 设计稿还原 | 参考图与实际实现左右对比 |
| 业务流程 | 登录态、跨页面操作、完整业务链路 |
| Bug 复现 | 重现问题并记录操作步骤 |
| 回归测试 | 修复前后结果对比 |
| 验收证据 | 截图、操作记录、实际结果 |

安装阶段检查 Ego 工具及配套 Skill，执行测试时再启动浏览器。

工作流可以定义自己的测试流程、验收标准和报告格式，共享底层浏览器操作能力。

## 六、Bundle 重新定位

### 6.1 保留的 Bundle

| Bundle | 专属能力 |
|---|---|
| `matt` | Matt Pocock 的 18 个工程 Skills |
| `moluoxixi` | Moluoxixi CLI、工程工作流、知识库与任务管理 |
| `trellis` | Trellis CLI、工程工作流、知识库与任务管理 |
| `lite-workflow` | 需求管理、方案评审、任务管理、多 Agent 协作 |
| `superpowers` | Superpowers 工程方法与需求评审 |

所有 Bundle 自动获得 Common 公共能力。

### 6.2 原有 Bundle 调整

| 原 Bundle | 调整方案 |
|---|---|
| `general` | 建议归入公共能力组合，保留兼容安装入口 |
| `development` | 迁入 `common/development`，取消独立 Bundle |
| `memory-superpowers` | 建议拆分为 Basic Memory 公共能力和 Superpowers Bundle |

Basic Memory 可以与任意工作流组合使用。

```text
Lite Workflow + Hindsight
Lite Workflow + Basic Memory

Matt + Hindsight
Matt + Basic Memory

Trellis + Hindsight
Trellis + Basic Memory

Superpowers + Hindsight
Superpowers + Basic Memory
```

### 6.3 Matt 工程技能

以下 18 个工程技能继续归属 Matt Bundle。

| | | |
|---|---|---|
| `ask-matt` | `code-review` | `codebase-design` |
| `diagnosing-bugs` | `domain-modeling` | `grill-with-docs` |
| `implement` | `improve-codebase-architecture` | `prototype` |
| `research` | `resolving-merge-conflicts` | `setup-matt-pocock-skills` |
| `tdd` | `to-spec` | `to-tickets` |
| `triage` | `wayfinder` | `wizard` |

其他 Bundle 可以单独声明需要其中某个技能。例如 LW 继续使用 `tdd` 和 `codebase-design`，无需安装完整 Matt。

### 6.4 默认安装数量预估

根据现有实际分发包计算，采用 Hindsight 模式。

| 安装组合 | 公共 Skills | 新增专属 Skills | 去重后总数 |
|---|---:|---:|---:|
| Common | 11 | 0 | 11 |
| Common + Matt | 11 | 18 | 29 |
| Common + Lite Workflow | 11 | 34 | 45 |
| Common + Matt + Lite Workflow | 11 | 50 | 61 |

Matt 与 LW 共享的 `tdd`、`codebase-design` 只计算一次。

以上数量不包含手动命令、可选扩展及初始化后产生的工作流入口。

## 七、安装命令设计

以下为拟议的 CLI 接口。

### 安装公共开发环境

```bash
airules common install development
```

### 安装 Bundle

```bash
airules install matt
airules install lite-workflow
airules install trellis
airules install moluoxixi
airules install superpowers
```

### 指定记忆服务及宿主

```bash
airules install matt --memory basic-memory

airules install lite-workflow --host codex

airules install lite-workflow --host claude

airules install lite-workflow --host all
```

### 查看当前环境

```bash
airules list
```

预期输出示例：

```text
AIRules

Common
  Tools
    ✓ CodeGraph
    ✓ Context Mode
    ✓ Context7
    ✓ ast-grep
    ✓ Ego Browser

  Memory
    ✓ Hindsight

  Skills
    ✓ Base             2
    ✓ Development      6
    ✓ Testing          1
    ✓ Memory           2

Bundles
  ✓ matt
  ✓ lite-workflow

Hosts
  ✓ Codex
  ✓ Claude Code

Total
  61 unique skills
  6 shared tools
```

### 更新和卸载

```bash
# 更新公共能力
airules common update

# 更新指定 Bundle
airules update matt

# 校验安装环境
airules verify

# 卸载指定 Bundle
airules uninstall matt
```

默认作用于当前项目，保留 `--project` 指定其他项目的能力。

## 八、安装流程

```text
执行安装命令
      │
      ▼
读取项目配置及安装记录
      │
      ▼
检查公共能力是否存在
      │
      ├── 已存在 → 校验版本与可用性
      │
      └── 不存在 → 安装公共能力
      │
      ▼
确定记忆服务
      │
      ├── Hindsight
      └── Basic Memory
      │
      ▼
解析 Bundle 专属依赖
      │
      ▼
检查重复、冲突与用户修改
      │
      ▼
安装或更新 Bundle
      │
      ▼
生成宿主配置与技能入口
      │
      ▼
校验并写入安装记录
```

## 九、多 Bundle 共存机制

### 首次安装 Matt

```text
.airules/
├── common/
│   ├── tools/
│   ├── memory/
│   ├── skills/
│   └── development/
└── bundles/
    └── matt/
```

### 继续安装 LW

```text
.airules/
├── common/                  # 完整复用
└── bundles/
    ├── matt/
    └── lite-workflow/       # 新增
```

### 卸载 Matt

```text
.airules/
├── common/                  # 继续保留
└── bundles/
    └── lite-workflow/
```

`lite-workflow` 仍然需要的共享技能和工具继续保留。

### 资产管理规则

- 相同来源、版本和内容的能力只安装一次。
- 同名不同内容的 Skill 阻止覆盖并报告冲突。
- 公共工具独立维护版本。
- 更新公共工具前检查所有 Bundle 的兼容性。
- 卸载时根据实际引用关系清理资产。
- 用户主动安装的公共环境单独记录。
- 用户已有配置、个人技能和业务数据始终保留。
- 安装或升级失败时恢复原有受管文件和配置。

现有 Trellis 与 Moluoxixi 的 `init-project` 同名冲突，以及 Matt 与 LW 扩展的 `code-review` 冲突，需要继续保留安装前检查。

## 十、AIRules 仓库源码结构

```text
AIRules/
├── capabilities/                # 原子能力
│   ├── codegraph/
│   ├── context-mode/
│   ├── context7/
│   ├── ast-grep/
│   ├── ego-browser/
│   ├── hindsight/
│   ├── basic-memory/
│   ├── frontend/
│   ├── productivity/
│   ├── engineering/
│   ├── workflow-tools/
│   └── agent-orchestration/
│
├── common/                      # 公共能力组合
│   ├── manifest.yaml
│   ├── tools.yaml
│   ├── memory.yaml
│   ├── skills.yaml
│   └── development.yaml
│
├── bundles/                     # 独立工作流
│   ├── matt/
│   ├── moluoxixi/
│   ├── trellis/
│   ├── lite-workflow/
│   └── superpowers/
│
├── hosts/                       # AI 宿主适配
│   ├── codex/
│   └── claude/
│
├── scripts/                     # 安装、更新、打包、校验
└── bin/                         # CLI 入口
```

| 层级 | 核心职责 |
|---|---|
| `capabilities` | 定义能力来源、版本、依赖及接入方式 |
| `common` | 定义所有项目共享的工具和技能组合 |
| `bundles` | 定义工作流及专属能力 |
| `hosts` | 将能力接入对应 AI 宿主 |
| `scripts` | 管理安装生命周期和分发过程 |

各 Bundle 保持独立构建能力，不依赖其他 Bundle 的源码。

## 十一、分发与版本管理

Common 与各 Bundle 分别管理版本。

```text
AIRules Installer
    │
    ├── Common
    │   ├── Tools
    │   ├── Memory
    │   └── Skills
    │
    └── Bundles
        ├── Matt
        ├── Lite Workflow
        ├── Trellis
        ├── Moluoxixi
        └── Superpowers
```

- 公共能力升级无需重新发布全部工作流。
- Bundle 可以声明兼容的 Common 版本范围。
- 独立分发包携带已确定版本的公共资产。
- 远程安装和独立分发包使用统一的依赖解析规则。
- 允许离线安装随包提供的资产。
- 外部服务和系统工具的就绪情况单独检测。

## 十二、迁移实施计划

| 阶段 | 实施内容 |
|---|---|
| 第一阶段 | 建立 Common 公共清单，调整默认工具和 Skills |
| 第二阶段 | 重构项目安装目录，引入公共资产管理和引用关系 |
| 第三阶段 | 拆分 Basic Memory 与 Superpowers，实现记忆服务选择 |
| 第四阶段 | 接入 Context Mode、ast-grep、Ego Browser 并验证宿主兼容性 |
| 第五阶段 | 迁移原有 Bundle、初始化脚本及历史安装记录 |
| 第六阶段 | 完成独立安装、升级、多套装共存、卸载和回滚验收 |

旧项目迁移前必须识别原有受管内容和用户手工修改。无法确认归属的内容保留并报告。

## 十三、最终验收标准

- [ ] 安装任意 Bundle 均获得统一的六项公共能力。
- [ ] `development` 不再作为独立 Bundle 分发。
- [ ] 默认使用 Hindsight。
- [ ] 命令指定个人模式后使用 Basic Memory。
- [ ] 个人模式无需安装 Superpowers。
- [ ] 四项已取消的能力不再出现在任何分发清单。
- [ ] 所有工作流共享 Ego Browser 测试能力。
- [ ] 多个 Bundle 共存时公共能力不重复安装。
- [ ] 单独更新或卸载 Bundle 不影响其他 Bundle。
- [ ] Codex 与 Claude Code 均可正确使用安装内容。
- [ ] 升级失败能够回滚。
- [ ] 不破坏用户已有配置、记忆和业务数据。
