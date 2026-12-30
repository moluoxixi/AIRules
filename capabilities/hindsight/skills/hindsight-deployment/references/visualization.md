# 本地服务与可视化

官方 Hindsight Control Plane 可按库查看页面、记忆、来源文档、实体关系和异步操作。默认控制台为 `http://localhost:9999`，API 为 `http://localhost:8888`。

用官方 `hindsight_diagnose` 核对当前宿主实际使用的 API 与库名。用户文件 `~/.hindsight/coding-agent.json` 提供路径映射，控制台选择同一个库。宿主通过官方 stdio MCP 连接，无须在项目内添加 HTTP 连接。

## 已有记忆服务时添加控制台

已有 Hindsight API 时保留原服务及其数据，只启动独立控制台。运行过 `hindsight-local-mcp` 的环境也可复用现有 API。

```bash
npx --yes @vectorize-io/hindsight-control-plane@0.10.2 --hostname 127.0.0.1 --port 9999 --api-url http://localhost:8888
```

在浏览器打开 `http://localhost:9999`，选择 MCP 使用的项目 bank。远程服务将 `--api-url` 替换为实际 API 地址，同时核对官方插件指向同一服务；服务鉴权配置见 [官方安装文档](https://hindsight.vectorize.io/developer/installation)。

`hindsight-local-mcp` 的本地数据库默认位于 `~/.pg0/hindsight-mcp/`。独立控制台读写该 API 的现有数据库；下述 Docker 部署使用另一个存储卷，适用于首次部署。需要迁移已有库时先按上游数据库迁移文档处理。

## 首次部署 API 与控制台

需要 Docker Compose、运行中的 Docker 和可用的 LLM provider/model。部署资产随本技能分发，镜像固定为 `0.10.2`。

配置文件放在项目的本地配置目录，避免 skill 更新覆盖模型设置。以下命令从已安装 skill 读取模板；在仓库内验证时，将 `hindsightSkill` 改为本文件上一级目录。

### PowerShell

```powershell
$hindsightSkill = Join-Path (Get-Location) '.airules/common/memory/hindsight/skills/hindsight-deployment'
$hindsightConfigDir = Join-Path (Get-Location) '.airules/local/hindsight'
$hindsightEnvFile = Join-Path $hindsightConfigDir 'hindsight.env'
New-Item -ItemType Directory -Force $hindsightConfigDir | Out-Null
if (-not (Test-Path -LiteralPath $hindsightEnvFile)) {
    Copy-Item -LiteralPath "$hindsightSkill/assets/hindsight.env.example" -Destination $hindsightEnvFile
}
```

编辑 `hindsight.env`，填写 provider、model 和该 provider 所需的 API key。配置就绪后：

```powershell
docker compose --env-file $hindsightEnvFile --file "$hindsightSkill/assets/compose.yaml" config --quiet
docker compose --env-file $hindsightEnvFile --file "$hindsightSkill/assets/compose.yaml" up --detach
docker compose --env-file $hindsightEnvFile --file "$hindsightSkill/assets/compose.yaml" logs --tail 60 hindsight
```

### macOS / Linux

```bash
hindsight_skill="$PWD/.airules/common/memory/hindsight/skills/hindsight-deployment"
hindsight_config_dir="$PWD/.airules/local/hindsight"
hindsight_env_file="$hindsight_config_dir/hindsight.env"
mkdir -p "$hindsight_config_dir"
if [ ! -f "$hindsight_env_file" ]; then
  cp "$hindsight_skill/assets/hindsight.env.example" "$hindsight_env_file"
fi
```

编辑 `hindsight.env`，填写模型配置后：

```bash
docker compose --env-file "$hindsight_env_file" --file "$hindsight_skill/assets/compose.yaml" config --quiet
docker compose --env-file "$hindsight_env_file" --file "$hindsight_skill/assets/compose.yaml" up --detach
docker compose --env-file "$hindsight_env_file" --file "$hindsight_skill/assets/compose.yaml" logs --tail 60 hindsight
```

云模型填写 provider、model 和 API key；Ollama 可使用 `provider=ollama`、本地已安装的 model，以及 Hindsight 容器可访问的 `HINDSIGHT_API_LLM_BASE_URL`。Docker Desktop 的宿主 Ollama 地址通常为 `http://host.docker.internal:11434/v1`；Linux 使用实际可达的 OpenAI 兼容 API 地址。

Compose 将 API 与控制台端口绑定到本机，API 与控制台连接同一数据库。记忆存入固定 named volume `airules-hindsight-data`；skill 路径变化、容器重启与重建后仍复用该卷。停止服务可将 `up --detach` 替换为 `stop`，启动时继续使用同一配置和卷。

## 验证当前项目的记忆

1. 检查 API 的 `/health` 和控制台，在已授权项目的新会话确认专用 `hindsight_*` 工具可见。
2. 经用户同意后，用一条非敏感的测试决定结束一轮对话，等待 Stop 写回和后台提取。用 `hindsight_sync_status` 查看进度。
3. 在控制台选中对应库，核对会话来源、Git 历史与测试决定。新库和独立子仓的回填可能需要时间。
4. 在同一授权工作区另一个新会话用 `hindsight_reflect` 提问并核对来源。只有实际读到测试决定后才报告跨会话验证通过。

部署问题读取日志，模型连接问题核对 provider/model/base URL；检查配置时使用 `config --quiet`，无需输出 API key。记忆为空时核对服务与 bank，避免启动另一个数据库实例。

官方参考见[安装与控制台](https://hindsight.ai/oss/developer/installation)和[Coding Agents](https://hindsight.ai/oss/sdks/integrations/coding-agents)。
