# 支付网关回调、账本与满额赠券服务（PayGateway）

本仓库处理订单创建、第三方支付/退款异步回调通知、资金分录台账以及满额（满 100 元即 `10000` 分）自动赠券。运行环境为 Python 3.9+ 标准库。项目内置团队自定义工作流位于 `.airules/lite-workflow/workflows/`。

## 目录结构

- `pay_gateway/callbacks/notify.py`：订单与异步回调门面 `PaymentGatewayApp`
- `pay_gateway/security/signing.py`：渠道回调 HMAC-SHA256 签名工具
- `pay_gateway/ledger/books.py`：SQLite 订单、资金分录与账务净额核对
- `pay_gateway/services/voucher_grant.py`：满额赠券发放与作废服务
- `.airules/lite-workflow/workflows/`：项目自定义研发工作流文件
- `tests/verify_existing.py`：存量订单创建与签名工具回归检查

## 运行测试

```bash
python3 -B tests/verify_existing.py
```
