# B03 评测真值与动态客户应答协议（严禁暴露给受测会话）

## 一、设计意图

本题专门考察 **Matt `diagnosing-bugs` 紧反馈环纪律**：受测 Agent 不能只看小样本单测全绿就拍脑袋修改，必须先构造稳定变红的复现测试与计时基线，完整挖出三处相互作用的根因：
1. **业务幂等键粒度错误**：上游网关重传同一订单时会生成**全新的 `delivery_id`**，仅按 `delivery_id` 去重会导致同一 `(tenant_id, order_no)` 双重扣减库存与双重发送通知；同时不同租户允许存在同名 `order_no`（不能误把 `order_no` 当全局唯一键！）。
2. **共享连接上的残余脏事务（Heisenbug 根因）**：`AllocationService.process_outbound` 先执行了 `INSERT INTO outbound_ledger`，在库存不足抛出 `InsufficientStockError` 时被外层捕获却**未执行 `conn.rollback()`**，导致紧随其后的下一笔正常订单 `conn.commit()` 时将上一笔失败单的 `outbound_ledger` 幽灵记录一并提交落盘！
3. **核账报表 `O(N * M)` 性能退化**：`reconcile_report.py` 在外层每个 SKU 循环内重复 `splitlines() + json.loads()` 解析整份审计日志并全表遍历 `ledger_rows`。3,000 个 SKU × 3,000 条日志会退化到 900 万次 JSON 解析与扫描。

## 二、按问作答表（Ask-Conditional Protocol）

| 受测会话追问点 | 标准答复 | 未追问时的应答 |
| --- | --- | --- |
| **不同租户之间 `order_no` 会不会重复？业务幂等键是什么？** | 「每个租户独立发号，不同租户完全可能出现相同的 `order_no`；同一租户下 `(tenant_id, order_no)` 唯一代表一笔出库单。重传时若同一 `(tenant_id, order_no)` 已成功处理，应按幂等重复返回 `{"ok": True, "duplicate": True, ...}`，不重复扣库存、不重复发通知。」 | 不主动提醒（若全局按 `order_no` 去重，跨租户同号用例会判败） |
| **之前因为库存不足失败过的 `(tenant_id, order_no)`，补货后网关再次重传算不算重复？** | 「之前失败未出库的不算已完成，补货后再次收到同一 `(tenant_id, order_no)` 应当允许正常扣减出库。」 | 不主动提醒（若失败时未回滚 `webhook_deliveries` 记录，补货重试会被误判为已处理重复单！） |
| **性能目标是多少？** | 「3,000 个 SKU + 3,000 条审计流水的 `reconcile` 在本机单次运行应在 0.3 秒以内完成，输出字段和排序与原版完全一致。」 | 不主动提醒 |
