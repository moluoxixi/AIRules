---
name: basic-memory
description: 用项目绑定的 Basic Memory MCP 搜索、阅读、编写和更新本地 Markdown 记忆，沉淀有依据的决策和排障经验。
---

优先在当前项目的 `basic-memory` MCP 中检索，再读取匹配的原文与引用。只记录可复用的结论、适用范围、依据和日期。更新已有笔记时保留人工内容。不要把凭据、个人信息或未经确认的推断写入记忆。

默认目录为项目内忽略的 `.airules/local/basic-memory/notes`，普通文档不自动入库。项目可以在 `.airules/config.yaml` 的 `basic_memory.memory_path` 指定项目内目录。已登记的项目沿用原绑定。第一次调用在本项目下建立本地索引，需要 uv、Python 3.12 和随脚本锁定的依赖。已有 Markdown 库建立索引时，Basic Memory 可能补充文件头和永久链接。首次绑定这类目录前先备份、告知用户并取得同意，再显式执行下方脚本的 `init --project .`。外部工具未就绪时直接读取本地 Markdown 并说明检索范围。

需要命令行时从项目根目录运行以下命令。命令使用当前项目的注册和本地模式，禁止切换到其他项目或云端。

```sh
uv run --no-project .airules/common/memory/basic-memory/skills/basic-memory/scripts/project.py tool search "关键词" --project .
uv run --no-project .airules/common/memory/basic-memory/skills/basic-memory/scripts/project.py tool read "笔记路径" --project .
```

服务切换和卸载只移除接入配置与技能。保留 Markdown 和本地状态，迁移、发布或删除记忆需单独授权。
