# 原有单需求全景图的维护与接手

本页适用于已有的 `panorama/1` 和历史交付卡。项目级三维全景图与新任务入口见[项目全景图](project.md)。

从云效工作项、原始请求、原型和已确认决定定位业务目标。先查项目入口或 `.requirements/active/*/model.json`，核对 `work.id`、原始来源、目标和范围。名字相似的卡各自可能只覆盖一个端或一批修复。范围冲突时保留双方依据和待确认点。

目标项目提供 `project-assistant/references/cloud-commands.md` 时，沿用该项目的来源核验约定。

原始来源为云效工作项时，先按目标项目 `project-assistant/references/cloud-commands.md` 使用命令读取正文、状态和关联。诊断后确认命令无法完成时可用正常授权页面只读兜底，核对同一组织/项目/工作项；权限原因不明先补证，不扩大授权。原型或附件本身需要页面展示时按其来源核验。

## 创建与更新

一个需要持续维护的需求使用固定目录，例如 `.requirements/active/reservation-cancel/`。模型是事实来源，工具生成离线可打开的 `handbook.html`。准备一份临时 JSON 草稿，内容为 `work` 对象。最小例子如下。

```json
{
  "id": "reservation-cancel",
  "title": "读者取消预约",
  "raw_request": "让读者取消尚未取件的预约，并能查到处理结果。",
  "source": "../../../spec/reservation.md",
  "goal": "读者在预约详情看到实际的取消结果。",
  "features": [{ "id": "cancel", "title": "取消并重新查询" }],
  "records": [
    {
      "id": "cancel-readback",
      "kind": "verification",
      "title": "取消后重新查询",
      "detail": "本机 SQLite 样例重新打开数据库后查询同一预约。",
      "features": ["cancel"],
      "expected": "状态为已取消",
      "actual": "独立连接读到已取消",
      "environment": "本机样例",
      "limitations": "线上入口和权限待验证",
      "sources": ["../../../evidence/local-cancel.json"]
    }
  ],
  "next": ["核对测试环境的取消后回读"]
}
```

```bash
python3 <技能目录>/scripts/panorama.py create .requirements/active/reservation-cancel --input /path/to/draft.json
python3 <技能目录>/scripts/panorama.py check .requirements/active/reservation-cancel
```

更新时从最新 `model.json` 的 `work` 制作临时草稿，保留既有标识、原话和历史。命令里的修订号取自制作草稿时读到的模型。若版本冲突，重新读取双方变更并合并。

```bash
python3 <技能目录>/scripts/panorama.py update .requirements/active/reservation-cancel --input /path/to/draft.json --revision 1
```

将模型和图页一起交付，移除临时草稿。已确认 JSON 完好而页面损坏时，用 `repair CARD --revision N` 从该版模型重新生成页面，再执行 `check`。模型损坏时从项目版本历史恢复。两份可随项目复制，所引用的政策、原始回执、输入和附件也要在相对路径或授权地址可达。

新建验证观察时，工具把项目内可读取原件的 SHA-256 写入该观察的 `sourceBindings`。旧观察保留发布时的依据，无摘要的历史材料保留为待核实。外部地址和纯文字来源没有本地字节凭证。阅读器比较当前文件与观察中固定的摘要；离线打开图页时可按所列摘要自行核对。配对命令 `check` 只检查模型和图页。

工具从 `.requirements` 推断项目根。其他位置使用最近的 Git 仓库或卡目录的父目录；在非 Git 项目的自定义位置发布时，可用 `--project /path/to/project` 指定本地证据的读取范围。

## 记录什么

功能退出当前范围时，从更新草稿的功能列表中移除它，或在保留的功能上写 `"retired": true`。工具保留其稳定 ID 和原有观察、移除当前流程指向它的连线，把只属于它的记录放入历史区。功能重新纳入时，沿用原 ID 并去掉该标记，按当前业务重新确认后续操作和证据。

- `features` 保存有用户结果的功能，`features[].next` 填实际可接续的功能 ID。顶层 `work.next` 写接手者可做的具体工作。记录的 `kind` 取 `rule`、`contract`、`decision`、`implementation`、`activity`、`verification` 或 `gap`，按需选用。
- 关键决定附实际来源、理由和适用范围。保留相互矛盾的原件以及待确认事项。决定或验证被订正时，在新记录的 `supersedes` 填旧记录 ID。发布工具会给被订正记录写入 `supersededBy`，图页在历史区保留原文、依据和指向订正记录的链接。`needsReview` 单独表示业务范围或实现依据是否变化。
- 接手早期只有 `supersedes` 的卡时，从订正记录的这个字段找到已被替代的结论。原卡可以照常核对；首次发布实际业务修改时，工具会给已有订正关系补上反向 ID，并在新版图页标出历史记录。各次观察仍保留当时登记的原件摘要。
- 重要实测写明预期、实际、代码或部署版本、环境、角色/数据条件和限制。`sources` 中的本地来源使用相对图页的路径。写入、回读、部署和业务验收分别根据实际事实表述。
- 接手先看业务目标、相关功能、适用的决定、证据和 `next`，沿来源核对当前检出和数据条件。工具维护修订号。与观察有关的功能或业务范围变化时，`applicability.needsReview` 提醒复核。外部系统或附件也可能单独变化，需要回到原件核对。

## 沿用已有材料

历史 `model.json` / `handbook.html` 可在项目阅读器中打开。如果旧卡本就代表同一需求，沿用其身份和原始工作项；需要以新格式继续时，在新目录建立受维护的入口，链接历史卡和证据，更新项目导航指向这个入口。两批修复涉及同一业务时，分别挂到对应功能。保留原始历史卡及其旧链接，勿以文件日期推定生效范围。

PR、issue、既有 Markdown 可承载局部变更，已有需求模型引用其来源。项目级导览按[业务说明](business.md)维护。单次局部工作可以由修改、相关验证和简短说明交付。
