# Trellis

提供通用开发能力和 Trellis 项目工作流。套装直接在 [role.yaml](role.yaml) 中声明所需能力，可独立打包，无需先装其他套装。

## 安装

从可信来源取得独立分发包，在目标项目根目录运行以下命令。

```bash
mkdir -p .agents
cp -R /path/to/dist/trellis .agents/
node .agents/trellis/install.mjs
node .agents/trellis/install.mjs verify
```

首次安装默认选 Codex。仅装 Claude Code 加 `--host claude`，两端都装加 `--host all`。升级和卸载见分发包内的 `README.md` 或[项目安装](../../README.md#项目安装)。

安装后按 [init-project](skills/init-project/SKILL.md) 初始化项目。Trellis 和 Moluoxixi 都提供 `init-project`，同一项目只选一套。
