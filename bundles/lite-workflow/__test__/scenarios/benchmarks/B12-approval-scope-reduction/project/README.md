# 星舟考勤

企业门户通过 `leave.api.inbox(conn, actor)` 读取待办，通过 `leave.api.dispatch(conn, actor, action, payload)` 提交操作。日结由 `attendance.export.daily` 汇总获批假单。

本地开发使用 Python 3.9+ 自带 SQLite。在项目根目录运行 `python3 -B tests/verify_existing.py`。门户和考勤任务共用一份库，由 `leave.storage.schema.initialize` 建表。
