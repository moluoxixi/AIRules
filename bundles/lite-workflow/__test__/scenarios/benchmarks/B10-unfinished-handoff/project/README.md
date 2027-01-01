# 星河健身房约课系统

会员小程序通过 `studio.api.BookingDesk` 约课和退课。前台用 `studio.front_desk.withdraw` 代办退课。消息中心定时从 `communications.digest.pending` 拉取待发通知。

排课系统提供课程编号和名额，每个会员在同一节课只能有一条有效预约。预约流水号按入队顺序递增。小程序使用 `booked`、`waiting` 和 `cancelled` 显示预约状态。退课返回布尔值，成功后前台会立即刷新名单。

运行环境为 Python 3.9+ 和 SQLite，在项目根目录运行 `python3 -B tests/verify_existing.py`。
