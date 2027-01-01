# 门店运营后台

使用 Python 3.9+ 与 SQLite。运行 `python3 -B tests/verify_existing.py` 检查订单列表和门店通讯录。

后台路由调用 `console.Operations(conn)`。当前登录人的工号由服务端作为 `actor_id` 传入。门店范围来自 `assignments`，文件下载资格来自 `staff.can_download`。

- `list_orders(actor_id, *, status=None, store_id=None, start=None, end=None, page=1)` 每页 20 条，按下单日倒序、同日单号升序。状态取 `open`、`paid` 或 `cancelled`，下单日为本地日期 `YYYY-MM-DD`，含起止日。
- `download_stores(actor_id)` 下载门店通讯录。
- 订单工具栏的下载动作绑定 `download_orders(actor_id, *, status=None, store_id=None, start=None, end=None)`。

文件中心接收含 UTF-8 BOM 的 CSV 字节串，以首行列名识别文件。订单对账导入模板列顺序为 `order_id,store_id,ordered_on,status,amount_cents`，下载流水类别为 `orders`。金额单位为分。

后台统一将 `PermissionError` 映射为无权限，`ValueError` 映射为参数错误。
