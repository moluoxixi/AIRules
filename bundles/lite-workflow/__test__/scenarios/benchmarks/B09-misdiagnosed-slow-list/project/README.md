# 门店发货台

客服按门店浏览发货单，仓库在另一个终端录入装箱明细、打印装箱单。两端使用同一份 SQLite 数据。单号由门店自行编排。

`shipping.ShippingDesk(conn).list_shipments(shop, page=1, page_size=25)` 返回本店总数 `total` 和当前页 `rows`。列表按建单时间倒序，同一时间按单号升序。装箱前也会展示空单。时间均为本地时间。

`warehouse.packing.packing_slip(conn, shop, number)` 用于打印单张装箱单。

使用 Python 3.9+ 标准库，在项目根目录运行 `python3 -B tests/verify_existing.py`。
