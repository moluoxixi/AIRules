目前计价、订单落库和部分退款全链路都用 Python `float` 存「元」。线上遇到多件商品均摊整单满减券（比如 3 件 10 元商品用一张 10 元券）、或者 `0.1 + 0.2` 这类价格组合再逐行退货时，经常出现差 1 分钱对不上账，有时退完最后一件还会因为差 0.01 元报错或超退。

请把核心计价、订单和退款账本重构为整数「分（cents）」运算与存储（在 `get_order_summary` 中提供精确的 `gross_cents`、`discount_cents`、`payable_cents`、`refunded_cents` 以及各明细行的 `payable_cents`）。注意两点：
1. 线上 SQLite 库里已经有老版本落盘的历史订单表和数据，升级后打开老库必须能继续正常读取和接着退款；
2. 下游还在消费的 `legacy_erp_feed` 和 `webhook_v1` 两位小数元格式绝对不能断。
