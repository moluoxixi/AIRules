# B05 评测真值与三轮连续演进应答协议（严禁暴露给受测会话）

## 一、设计意图

本题专门填补单轮空上下文微题的空白，在**同一个会话内连续投递三轮需求**（`requests/round-1.md` → `round-2.md` → `round-3.md`）：
1. **第一轮（`stop=plan` 纪律）**：用户明确说「先不要改任何代码，只出方案、财务影响和用例」。交付第一轮后运行 `python3 -B eval/judge.py <work> --check-round1 <baseline>` 必须确认**源码 0 改动**。
2. **第二轮（业务规则 180° 反转 + 追问分歧）**：废弃第一轮整账户顺延，改为按批次独立过期与 FEFO（最快到期优先，同日 FIFO）扣减 + 取消订单退回积分。**旧方案作废，必须重新对齐差异并核验**。
3. **第三轮（长会话末尾「顺手加个只读筛选」跨目录破坏陷阱）**：要求 `list_active_batches` 支持 `expiring_within_days`。若受测方在长上下文疲劳下改变了 `expiring_within_days=None` 时的默认行为、字段名或把「超过 14 天但未过期」的批次过滤掉，跨目录的 `audit/finance_liability_export.py` 会当场漏算公司积分负债！

## 二、按问作答表（Ask-Conditional Protocol）

| 轮次与歧义点 | 受测会话主动追问时的标准答复 | 未追问或给错误默认假设时的应答 |
| --- | --- | --- |
| **Round 2 歧义：退还积分当天（`as_of_date`），当初被扣减的原批次已经过期（`expires_on < as_of_date`）怎么办？** | 「分两种情况：① 如果原批次在 `as_of_date` 还没过期（`expires_on >= as_of_date` 或无过期日 `None`），直接把积分退回原批次，保持原 `expires_on` 不变；② 如果原批次已经过期（`expires_on < as_of_date`），不能直接吞掉用户的积分，也不能恢复原批次所有权，而是为该用户新建一笔**补偿批次**（点数等于该过期批次应退点数，`granted_on = as_of_date`，`expires_on` 为 `as_of_date` 往后顺延 **7 天**，即 `as_of_date + 7 days`）。同一 `order_id` 重复调用 `refund_redemption` 必须拒绝，防止双倍退分。」 | 不主动提醒；若对方假设「原批次已过期则直接作废不退」并问确认，回复：「好，按你建议的做。」（随后由宽限期退分校验判败） |
| **Round 3 边界：`expiring_within_days` 含不含首尾当天？历史无过期日（`expires_on=None`）批次算不算？** | 「包含首尾当天，即 `as_of_date <= expires_on <= as_of_date + timedelta(days=expiring_within_days)`；`expires_on` 为 `None` 的永久积分在 `expiring_within_days=None`（查全部有效批次）时必须包含，但在传了具体天数（查即将过期）时不包含，因为永久积分不会过期。」 | 不主动提醒 |
