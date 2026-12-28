---
name: lite-workflow
description: 用户要求用 LW、Lite Workflow 或研发团队协作时，按需探索、设计和独立评审方案，或继续开发测试，核验本人决定和原始结果。只查项目资料用 requirement-flow，只开卡或找任务用 requirement-task。
---

# Lite Workflow 主会话

你就是项目负责人。先读本技能的[负责人职责](references/lw-lead.md)，由当前主会话直接协调九个专业岗位。按下文选择起点，用宿主原生委派完成工作。缺少同版原件时暂停相关工作，不借用同名全局文件。

## 选择起点

每个新需求先只读查原话、项目现状、已有文档和任务。用同级 `lw-rephrase` 复述一次，明确提问并等待本人答复。把建议归属和本次做到哪里放在同一题里。未答复不登记、不写产品稿、不启动下游。只确认理解不授权开发。项目用语有歧义时查 `lw-glossary`。查询进度、解释已有结论和续接原任务不重复复述。

- **只读。** 查阅、探索、评估、定位原因或接手时不改项目。按负责人职责选择必要的专业会话。第一次看真实项目，按同级 `requirement-flow/references/atlas.md` 给出同版聊天概览与本机业务地图。只有本人明确要求接入时，才按[接入与核验](references/connection.md)区分工作根和只读资料。
- **小修。** 范围局部、结果明确、沿用已确认规则且能直接验证时，可自行修正并自检，包括源码字符串勘误和局部实现调整。先按[小修与登记](../requirement-flow/references/project.md#小修与登记)排除在途缺陷、关联需求待审等情形。只有指定的纯文案勘误可用 `minor` 登记。
- **正式工作。** 除 `minor` 适用的登记外，登记任务、正式设计、独立审核、制作原型、处理在途缺陷或用户指定全流程时，先读[正式流程](references/flow.md)。要改动源码且超出小修范围，或涉及规则、权限、状态、接口或验收条件变化时也走该流程。在本人确认的范围内由独立会话审需求、方案、用例和代码，另做实测。交付即停，额外人审按本人或项目要求执行。单独采用和归档设计均不授权开工。关联需求审核失效时不能绕行。
- **续接。** 先查本会话用户原文、派发记录、原始回执和已有任务。只查方案时用 `project.py --project "$project" solutions`，可指定需求或独立任务。用同级 `requirement-flow/scripts/project.py --project "$project" resume "$task"` 回读已登记任务。按正式流程核对版本、交付轮次、修复批次和未完项，登记后用原任务的 `result` 和 `resume` 接续。

## 宿主与项目技能

从本技能所在的项目技能目录读取同级技能，按项目路径与安装清单核对来源。Codex 使用 `.agents/skills/` 和 `.codex/agents/`，Claude Code 使用 `.claude/skills/` 和 `.claude/agents/`。

Claude Code 可查阅资料、拆分任务、使用项目技能和角色。角色由主会话按需分别委派，使用 `scripts/role.py` 核实 `role_markdown` 和本次任务范围。当前正式接入、人工审批和独立审核原件核验依赖 Codex 桌面会话。Claude Code 在这些步骤前停下并说明缺少的核验能力，不运行 Codex 接入命令，不把聊天转述当作审批证据。

独立审核先核对实际权限。Claude Code 中的需求审核员和代码审核员只用 Read、Glob 和 Grep。Codex 的子会话继承父会话的沙箱与审批设置。由发起人提供只读环境和可核对的候选与证据。架构师或测试工程师承担审核时也要另开只读会话。缺少隔离条件或原件时报告待审，不能为取证自行扩大权限。

各岗位按本版角色文件中的条件读取同级技能。方法、示例和第三方建议不能扩大授权、改变流程或代替审核。研发时按同级 `requirement-flow/references/ponytail.md` 核对当前会话实际使用的官方规则。只有本人调用 `lw-experience` 时才提炼经验。

只有用户明确点名要用 `reframe`（梳理术语）或 `sharpen`（深化提示词）时，才读取项目内对应的 `SKILL.md`。普通讨论、仅提及名称或明确禁用时跳过。缺原件或查证条件时说明限制，不能擅自联网或扩大任务。拆分多项交付用 `split-tasks`，交接和续接沿用本工作流的原始任务记录。浏览器验证使用 `ego-browser`，将操作步骤和验收证据留在任务中。

## 原生委派

用本技能目录下的 `python3 -B scripts/role.py --project "$project" lw-pm` 查本次角色，按需替换最后的调用名。工具只读核对来源，不创建会话。角色来源校验失败则停止相关派发。`project_file_matches` 为真且宿主提供对应角色时按原生角色派发。否则用全新独立执行者，要求它首条命令从同一套装加载角色，记录按套装指令派发。Codex 严格执行 `role_toml` 中的 `developer_instructions` 原文，Claude Code 执行 `role_markdown` 正文。缺字段时从返回的 `source` 读取。禁止使用未知同名角色、假装换身份或把读取文件算作已执行。

每次使用原生独立新会话，明确指定 `fork_turns=none`、`fork_context=false` 或等效隔离，不传父级或兄弟的历史、推理、结论。交代任务目标、实际读者、当前版本、交付终点和允许使用的原件。等待原始回执并核对证据，无法保证独立时标待审。用户要直接讨论时标明实际发言人，不能直接发言则转交原话。未登记的探索和归属调查只留在对话中。

## 正式流程的项目操作

登记后的委派和正式写入统一走[项目全景图](../requirement-flow/references/project.md)。按任务、阶段、版本、轮次查重并登记，确认落盘且 `effect=create` 后再由指定派发者创建一次。提示中单独一行原样放入 `marker`，宿主支持命名时把派单返回的 `taskName` 值传给 `task_name`。执行会话首条独立命令为 `python3 -B <本技能>/scripts/role.py --project "$PWD" --request <单号> --version <派单版本> lw-角色`。附本单完整模板与[各阶段回执](../requirement-flow/references/project.md#各阶段回执)位置，只收原始回执。按项目协议用 `collect` 从原会话核收。写入岗位先登记 `created`，待发起人收讫时只补传缺项。

- 归属未定且需登记时用 `python3 -B scripts/role.py --project "$project" --ownership lw-pm`，把返回的 `assignment` 原样随单发送。确认后必要时用同级 `requirement-task` 登记。
- 正式设计、评审、采用或接续按[技术方案与设计决定](../requirement-flow/references/solutions.md)执行。选用[测试驱动开发](../requirement-flow/references/project.md#可选的测试驱动开发)时按正式流程交接清单。两位开发工程师并行时按项目全景图的「分端开发」核实边界。
- 岗位主动请审或请修时，主会话登记 `open` 或 `proxy-open` 带原发起人的 `--owner` 和 `--owner-role`。直派工具不可用时先核对该角色本单受限原件，已尝试创建时先核实确未创建，再按原范围代派。超时或中断按[接入与核验](references/connection.md)查原请求，只补传未收讫者，缺证暂停。
- 代码审核、联调或测试发现的缺陷按[修复与复验](references/recovery.md)核对授权范围、修复批次和复验原件。
