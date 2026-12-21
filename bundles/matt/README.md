# Matt

在通用开发能力上加入 [Matt Pocock 的工程技能](../../capabilities/engineering/capability.yaml)，包括 `tdd` 和 `code-review`。套装直接在 [role.yaml](role.yaml) 中声明所需能力，可独立打包，无需先装其他套装。

## 安装

从可信来源取得独立分发包，在目标项目根目录运行以下命令。

```bash
mkdir -p .agents
cp -R /path/to/dist/matt .agents/
node .agents/matt/install.mjs
node .agents/matt/install.mjs verify
```

首次安装默认选 Codex。仅装 Claude Code 加 `--host claude`，两端都装加 `--host all`。升级和卸载见分发包内的 `README.md` 或[项目安装](../../README.md#项目安装)。

与 Lite Workflow 共用项目时，选择默认的 LW 技能。LW 的可选扩展也包含 `code-review`，两个版本不能写入同一路径。
