# General

`general` 提供长期记忆、skill 编写和知识整理等通用能力。套装在 [`role.yaml`](role.yaml) 中选择 `common`，共享资产随独立包交付。

## 安装

在已有项目根目录用 Node.js 安装可信独立包。首次默认只装 Codex，选 Claude Code 加 `--host claude`，两端都装加 `--host all`。更新及卸载见[项目安装](../../README.md#项目安装)。

```bash
mkdir -p .agents
cp -R /path/to/dist/general .agents/
node .agents/general/airules-install.mjs
node .agents/general/airules-install.mjs verify
```

安装后可在宿主中直接使用以下能力：

| Skill | 用途 |
|---|---|
| `hindsight-memory` | 按项目回忆和保存已确认的信息，查看记忆控制台 |
| `hindsight-docs` | 查询 Hindsight API、部署和高级配置 |
| `create-skill` | 编写或修订通用 skill |
| `spec-organization` | 整理文档目录、索引和链接 |

唯一 MCP 是 Hindsight，默认地址为 `http://localhost:8888/mcp/`。安装器分发连接配置和可视化部署资产，运行记忆服务需要配置模型。

## 使用

```text
请整理这个项目的文档目录、索引和链接。
请记住我们已确认的结论、理由和下一步验证条件。
回忆这个项目之前的决定，并核对是否仍适用。
打开当前项目的记忆可视化，查看保存的事实和实体关系图。
```

记忆控制台默认位于 `http://localhost:9999`。在控制台选择与 MCP 相同的项目 bank，查看事实、来源文档、实体关系图和异步操作状态。已有 Hindsight API 时只需添加控制台；首次部署可使用随 `hindsight-memory` skill 分发的 Docker Compose。操作步骤见 [记忆可视化](../../capabilities/common/skills/hindsight-memory/references/visualization.md)。

候选方案与已确认结论分别标注状态；只有确认保存成功后才报告记忆已写入。

## 在其他套装复用

在目标套装的 `provides.capabilities` 中直接加入 `common`。该套装将使用相同的[公共能力](../../capabilities/README.md#套装组合)，无须安装或读取 `general`。
