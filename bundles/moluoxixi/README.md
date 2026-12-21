# Moluoxixi

提供通用开发能力、套装自带的 CLI 源码和 Moluoxixi 项目工作流。套装直接在 [role.yaml](role.yaml) 中声明所需能力，可独立打包，无需先装其他套装。

## 安装

从可信来源取得独立分发包，在目标项目根目录运行以下命令。

```bash
mkdir -p .agents
cp -R /path/to/dist/moluoxixi .agents/
node .agents/moluoxixi/install.mjs
node .agents/moluoxixi/install.mjs verify
```

首次安装默认选 Codex。仅装 Claude Code 加 `--host claude`，两端都装加 `--host all`。升级和卸载见分发包内的 `README.md` 或[项目安装](../../README.md#项目安装)。

安装后按 [init-project](skills/init-project/SKILL.md) 构建并初始化项目。Moluoxixi 和 Trellis 都提供 `init-project`，同一项目只选一套。
