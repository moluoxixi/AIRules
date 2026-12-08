> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Ordinary source checks, in-batch version changes and known-task eviction

Local candidate on HEAD 9938d04, 2026-11-27. Root actual HTTP/IAB validation and cleanup are complete. reader-source-state-check.json independently checks succeeded/current: six formal Vitest files 133/133 (inner Reader Python 78, ordinary doctor 22), typecheck, ten-file lint and additional ESM doctor 22. The previous 121-item receipt is stale. Full independent audit remains pending. candidate-role contains all 187 role files, with exact bytes/modes manifest; candidate.patch covers tracked diffs only. No commit, installation or remote synchronization.

`initial-ordinary/` contains a guide referring to CSV, TXT, ordinary model.json and an unchanged valid attachment. Actual initial HTTP confirms four ordinary source checks, no original-task identity, and metadata without attachment text; see ordinary-initial-metadata.json.

`initial-race/`, `initial-race-r2/` and controlled-race.py are an isolated timing fixture. The wrapper imports the real current Reader and uses its HTTP server. When explicitly armed, it changes only the owned terms.md and task/model.json after catalog metadata returns and before streamed records are iterated. It records the real emitted metadata rows while omitting text. This is a controlled timing test, not a claim about spontaneous user behavior, and does not modify production code.

`initial-evicted/` has 500 automatically discovered healthy task pairs and no business Markdown references to those tasks. Actual initial HTTP warmed the same Reader process and confirmed all four saved versioned/original addresses for the last task return 200; source metadata includes its model. After adding an earlier pair, the same process and old browser catalog diagnosed capacity 413 for that task, including its hot-batch card and both saved original/version addresses. Physical removal then returned 404. Exact records are in evicted-capacity-http.json, evicted-deleted-http.json and ui-observations.json.

`initial-linked-limit/` contains 501 healthy pairs referenced only from business Markdown and an explicitly empty task directory. Actual HTTP with index.md gives 500 tasks and one warning that includes both business-entry/task-directory recovery. With narrow.md and the same empty task directory, the identical four excluded-task addresses return 200 instead of 413. See linked-scope-http.json.

All data is synthetic and owned by this task. No real Chenlie material was changed. No whole-repository, minimum-Node, Windows, Claude/Fable or current GPT-6.2 + Ponytail combination result is claimed.

Actual ordinary-source delete/change/exact-byte-restore, controlled two-row 409, valid attachment and ordinary model.json boundary results are in ui-observations.json and ordinary-* metadata/HTTP files. race-fired.json and race-batch-metadata.json record the injected timing and real emitted statuses. cleanup.json confirms all five synthetic services, three test tabs and the owned temporary root were closed/removed. These artifact copies are intentionally retained for review.
