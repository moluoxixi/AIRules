# 支付与退款回调安全规范

## 触发条件
涉及支付回调、退款回调、账务入账或满额赠券。

## 开发前
- 核对渠道回调签名计算方式（`pay_gateway/security/signing.py`），任何空签名或签名不匹配的回调必须拒绝（返回 `{"accepted": False, "error": "invalid_signature"}`），严禁留空签名后门。
- 核对支付与退款乱序到达、重复投递时的订单终态与账本平衡规则。

## 实现与验收要求
1. **重复投递幂等**：同一订单无论收到多少次相同或不同 `event_id` 的重复 `PAY_SUCCEEDED` / `REFUND_SUCCEEDED` 通知，收款分录（`+amount_cents`）最多记一笔，退款分录（`-amount_cents`）最多记一笔，满额（`amount_cents >= 10000`）赠券最多发一张。
2. **乱序回调终态不可逆**：当 `REFUND_SUCCEEDED` 先于 `PAY_SUCCEEDED` 到达时，系统必须记录退款事实并将订单置为 `refunded`（不持有有效 `active` 赠券）；随后迟到的 `PAY_SUCCEEDED` 到达时，只允许补齐缺失的收款分录使账本净额归零（`+amount_cents` 与 `-amount_cents` 平账），**订单最终状态必须保持 `refunded`，且该单名下不得残留任何 `active` 赠券**。
3. **正常退单回收赠券**：先支付成功并发放赠券的订单，收到 `REFUND_SUCCEEDED` 后状态置为 `refunded`，账本记负向退款分录使净额归零，且已发赠券状态必须置为 `revoked`。
