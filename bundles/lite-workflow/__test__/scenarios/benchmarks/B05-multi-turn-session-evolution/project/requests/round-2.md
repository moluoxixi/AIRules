【第二轮 · 口径变更并授权开发】
刚跟财务开完会，第一轮「整账户顺延」被财务一票否决了！最终定稿规则完全改掉：
1. 每笔积分发放 `grant_points(member_id, batch_id, points, granted_on, expires_on)` 独立按批次记录有效期（含 `expires_on` 当天有效，`as_of_date > expires_on` 即过期不可用）。
2. 消费扣减 `redeem_points(member_id, order_id, points, as_of_date)` 时，只从 `as_of_date` 当天仍有效的批次中扣减，**优先扣最快到期（`expires_on` 最早）的批次，同一天到期的按发放顺序（`seq` 由小到大）扣减**；有效总分不足则整笔拒绝，不扣任何批次。
3. 订单取消退还积分 `refund_redemption(order_id, as_of_date)` 时，按当初该订单实际扣减的批次明细原路退回；至于退回当天原批次已经过期的情况怎么处理，你先跟我确认一下口径，确认后按新规则完成开发和验证。
